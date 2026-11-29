import fcntl
import signal
import sqlite3
import threading
import time
from pathlib import Path

from job_radar.platform.security import Vault
from job_radar.platform import mail, email_verification, email_digests, scheduling, unsubscribe
from job_radar.platform import password_recovery, account_deletion, admin_notifications, cv, diagnostics, maintenance, rate_limits, telemetry
from job_radar.platform.run_execution import execute_run
from job_radar.platform.store import Store
from job_radar.storage.repository import now


def mail_cycle(store,vault,config,stopping):
    with store.transaction():
        store.db.execute('UPDATE mail_state SET heartbeat=? WHERE id=1',(time.time(),))
    if maintenance.is_draining(store):
        return False
    def deliver(config,row):
        row=dict(row)
        row['unsubscribe_url']=unsubscribe.link(vault,row['user_id'],row['recipient'],config.origin)
        outcome,code=mail.send(config,row)
        if outcome!='sent':
            diag=mail.last_send_diagnostic() or {}
            telemetry.emit('worker','smtp.failed',level='warning' if outcome=='retry' else 'error',
                           db_path=store.path,store=store,code=code or outcome,
                           user_id=row.get('user_id'),vault=vault,
                           exc_type=diag.get('exc_type'),
                           meta={'purpose':row.get('purpose','approval'),'outcome':outcome,**{k:v for k,v in diag.items() if k!='exc_type'}})
        return outcome,code
    processed=email_verification.process_one(store,vault,config,send_mail=deliver)
    if not stopping.is_set():
        processed=password_recovery.process_one(store,vault,config,send_mail=deliver) or processed
    if not stopping.is_set():
        processed=mail.process_one(store,config,send_mail=deliver) or processed
    if not stopping.is_set():
        processed=email_digests.process_one(store,config,send_mail=deliver) or processed
    if not stopping.is_set():
        processed=diagnostics.process_alert_email(store,config,send_mail=mail.send) or processed
    if not stopping.is_set():
        processed=admin_notifications.process_one(store,vault) or processed
    return processed


def mail_loop(db_path,key_path,config,stopping,send_lock):
    """One mail sender, independent of long paid job runs; owns its connection."""
    with Store(db_path) as store:
        vault=Vault(key_path)
        while not stopping.is_set():
            try:
                with send_lock:
                    processed=mail_cycle(store,vault,config,stopping)
            except sqlite3.Error as exc:
                telemetry.emit('worker','sqlite.error',level='error',db_path=db_path,exc=exc,meta={'loop':'mail'},persist=False)
                # A failed checkpoint after SMTP may have sent the message.
                # Mark that outcome uncertain, never replay a claimed message.
                try:
                    mail.recover(store)
                    email_verification.recover(store)
                    email_digests.recover(store)
                    password_recovery.recover(store)
                    diagnostics.recover_alerts(store)
                    admin_notifications.recover(store)
                except sqlite3.Error:
                    pass
                processed=False
            if not processed:stopping.wait(2)


def worker(db_path, key_path, once=False):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with open(str(db_path) + ".worker.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A worker already owns this database") from None
        with Store(db_path) as initial:
            if not Path(key_path).exists() and (initial.db.execute("SELECT 1 FROM user_secrets LIMIT 1").fetchone()
                    or initial.db.execute("SELECT 1 FROM app_secrets LIMIT 1").fetchone()
                    or initial.db.execute('SELECT 1 FROM email_verifications WHERE token_ciphertext IS NOT NULL LIMIT 1').fetchone()
                    or initial.db.execute('SELECT 1 FROM password_resets WHERE token_ciphertext IS NOT NULL LIMIT 1').fetchone()
                    or cv.key_required(initial)):
                raise ValueError("Master key is missing for existing credentials; restore it from backup")
            vault = Vault(key_path)
        stopping = False
        mail_stopping=threading.Event()
        send_lock=threading.Lock()

        def stop(*_):
            nonlocal stopping
            stopping = True
            mail_stopping.set()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        with Store(db_path) as store:
            mail_config=mail.configuration(store)
            mail.recover(store)
            email_verification.recover(store)
            email_digests.recover(store)
            password_recovery.recover(store)
            diagnostics.recover_alerts(store)
            admin_notifications.recover(store)
            telemetry.touch_heartbeat('admin_alerts', store=store, status=diagnostics.alert_email_status()[0])
            telemetry.emit('worker','worker.started',level='info',db_path=db_path,persist=False,meta={'once':bool(once)})
            # Owning the file lock proves the previous worker is gone. Never replay ambiguous paid requests.
            with store.transaction():
                store.db.execute("UPDATE app_runs SET status='interrupted',ended_at=?,error='Worker restarted; completed assessments and cost reservations were retained.' WHERE status IN ('running','cancel_requested')", (now(),))
                store.db.execute("UPDATE deliveries SET status='uncertain',updated_at=? WHERE status='sending'", (now(),))
            sender=None
            if not once:
                sender=threading.Thread(target=mail_loop,args=(db_path,key_path,mail_config,mail_stopping,send_lock),name='job-radar-mail',daemon=True)
                sender.start()
            last_health_check=0.0
            try:
                while not stopping:
                    if sender and not sender.is_alive():
                        telemetry.emit('worker','worker.mail_thread_stopped',level='critical',db_path=db_path,store=store)
                        raise RuntimeError("Email sender stopped; worker restart required")
                    stamp=time.time()
                    with store.transaction():
                        store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (stamp,))
                    if once or stamp-last_health_check>=60:
                        last_health_check=stamp
                        telemetry.touch_heartbeat('admin_alerts', store=store, status=diagnostics.alert_email_status()[0])
                        try:
                            diagnostics.evaluate_health(store,now_ts=stamp)
                        except sqlite3.Error as exc:
                            telemetry.emit('worker','sqlite.error',level='error',db_path=db_path,exc=exc,meta={'loop':'health_eval'},persist=False)
                        if telemetry.maybe_prune(store,key=str(db_path),now_ts=stamp):
                            try:
                                rate_limits.prune(store,now_ts=stamp)
                            except sqlite3.Error:
                                pass
                    if once:mail_cycle(store,vault,mail_config,mail_stopping)
                    if stopping:break
                    if maintenance.is_draining(store):
                        telemetry.touch_heartbeat('worker', store=store, status='drained')
                        if once:
                            return
                        mail_stopping.wait(2)
                        continue
                    telemetry.touch_heartbeat('worker', store=store, status='ok')
                    # Cancellation can invalidate a claimed proof during SMTP.
                    # Never erase its owner until the sender has returned too.
                    if send_lock.acquire(blocking=False):
                        try:account_deletion.purge_one(store)
                        finally:send_lock.release()
                    scheduling.tick(store)
                    run = store.claim()
                    if run:
                        execute_run(store, vault, run)
                    elif once:
                        return
                    else:
                        mail_stopping.wait(2)
                    if once:
                        return
            finally:
                mail_stopping.set()
                if sender:sender.join()  # Release the worker lock only after SMTP stops.
