from concurrent.futures import ThreadPoolExecutor
import fcntl
import os
import signal
import sqlite3
import threading
import time
from pathlib import Path

from job_radar.platform.security import Vault
from job_radar.platform import mail, email_verification, email_digests, scheduling, unsubscribe
from job_radar.platform import password_recovery, account_deletion, admin_notifications, cv, diagnostics, maintenance, mcp_oauth, rate_limits, telemetry
from job_radar.platform.run_execution import execute_run
from job_radar.platform.store import Store
from job_radar.storage.repository import now

DEFAULT_WORKER_CONCURRENCY = 4
MAX_WORKER_CONCURRENCY = 8


def _worker_concurrency() -> int:
    raw = os.getenv("JOB_RADAR_WORKER_CONCURRENCY", str(DEFAULT_WORKER_CONCURRENCY)).strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_WORKER_CONCURRENCY
    return max(1, min(MAX_WORKER_CONCURRENCY, value))


def _recover_mail_senders(store) -> None:
    mail.recover(store)
    email_verification.recover(store)
    email_digests.recover(store)
    password_recovery.recover(store)
    diagnostics.recover_alerts(store)
    admin_notifications.recover(store)


HEARTBEAT_INTERVAL_SECONDS = 15.0


def mail_cycle(store,vault,config,stopping,*,touch_heartbeat: bool = True):
    if touch_heartbeat:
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
        last_heartbeat=0.0
        while not stopping.is_set():
            try:
                now_ts=time.time()
                need_hb=(now_ts-last_heartbeat)>=HEARTBEAT_INTERVAL_SECONDS
                with send_lock:
                    processed=mail_cycle(store,vault,config,stopping,touch_heartbeat=need_hb)
                if need_hb:
                    last_heartbeat=now_ts
            except sqlite3.Error as exc:
                telemetry.emit('worker','sqlite.error',level='error',db_path=db_path,exc=exc,meta={'loop':'mail'},persist=False)
                # A failed checkpoint after SMTP may have sent the message.
                # Mark that outcome uncertain, never replay a claimed message.
                try:
                    _recover_mail_senders(store)
                except sqlite3.Error:
                    pass
                processed=False
            if not processed:stopping.wait(2)


def _run_in_worker_thread(db_path, key_path, run):
    with Store(db_path) as run_store:
        run_vault = Vault(key_path)
        return execute_run(run_store, run_vault, run)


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
        concurrency = 1 if once else _worker_concurrency()
        batch_limit = max(1, concurrency - 1) if concurrency >= 2 else concurrency

        def stop(*_):
            nonlocal stopping
            stopping = True
            mail_stopping.set()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        with Store(db_path) as store:
            mail_config=mail.configuration(store)
            _recover_mail_senders(store)
            telemetry.touch_heartbeat('admin_alerts', store=store, status=diagnostics.alert_email_status()[0])
            telemetry.emit('worker','worker.started',level='info',db_path=db_path,persist=False,meta={'once':bool(once),'concurrency':concurrency})
            # Owning the file lock proves the previous worker is gone. Never replay ambiguous paid requests.
            with store.transaction():
                store.db.execute("UPDATE app_runs SET status='interrupted',ended_at=?,error='Worker restarted; completed assessments and cost reservations were retained.' WHERE status IN ('running','cancel_requested')", (now(),))
                store.db.execute("UPDATE deliveries SET status='uncertain',updated_at=? WHERE status='sending'", (now(),))
            sender=None
            pool=None
            active_futures={}  # future -> priority
            if not once:
                sender=threading.Thread(target=mail_loop,args=(db_path,key_path,mail_config,mail_stopping,send_lock),name='job-radar-mail',daemon=True)
                sender.start()
                if concurrency > 1:
                    pool=ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix='job-radar-run')
            last_health_check=0.0
            last_worker_hb=0.0
            last_worker_status=None
            try:
                while not stopping:
                    if sender and not sender.is_alive():
                        telemetry.emit('worker','worker.mail_thread_stopped',level='critical',db_path=db_path,store=store)
                        raise RuntimeError("Email sender stopped; worker restart required")
                    for done in [fut for fut in active_futures if fut.done()]:
                        active_futures.pop(done, None)
                        try:
                            done.result()
                        except Exception as exc:
                            telemetry.emit('worker','worker.run_thread_error',level='error',db_path=db_path,store=store,exc=exc)
                    stamp=time.time()
                    draining_now = maintenance.is_draining(store)
                    desired_status = (('drained' if not active_futures else 'draining') if draining_now else 'ok', len(active_futures))
                    if once or (stamp - last_worker_hb >= HEARTBEAT_INTERVAL_SECONDS) or desired_status != last_worker_status:
                        with store.transaction():
                            store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (stamp,))
                            telemetry.touch_heartbeat(
                                'worker',
                                store=store,
                                status=desired_status[0],
                                meta={'active_runs': len(active_futures), 'concurrency': concurrency} if not draining_now else None,
                            )
                        last_worker_hb = stamp
                        last_worker_status = desired_status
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
                                mcp_oauth.prune(store,stamp)
                            except sqlite3.Error:
                                pass
                    if once:mail_cycle(store,vault,mail_config,mail_stopping)
                    if stopping:break
                    if draining_now:
                        if once:
                            return
                        mail_stopping.wait(1 if active_futures else 2)
                        continue
                    # Cancellation can invalidate a claimed proof during SMTP.
                    # Never erase its owner until the sender has returned too.
                    if not active_futures and send_lock.acquire(blocking=False):
                        try:account_deletion.purge_one(store)
                        finally:send_lock.release()
                    if once:
                        scheduling.tick(store)
                        run = store.claim()
                        if run:
                            execute_run(store, vault, run)
                        return
                    for _ in range(8):
                        if not scheduling.tick(store):
                            break
                    claimed_any = False
                    if pool is None:
                        run = store.claim()
                        if run:
                            claimed_any = True
                            execute_run(store, vault, run)
                    else:
                        while len(active_futures) < concurrency and not stopping and not maintenance.is_draining(store):
                            batch_in_flight = sum(1 for prio in active_futures.values() if prio >= 1)
                            interactive_only = batch_in_flight >= batch_limit
                            run = store.claim(interactive_only=interactive_only)
                            if not run:
                                break
                            claimed_any = True
                            fut = pool.submit(_run_in_worker_thread, db_path, key_path, run)
                            active_futures[fut] = int(run.get('priority') or 0)
                    if not claimed_any:
                        mail_stopping.wait(1 if active_futures else 2)
            finally:
                mail_stopping.set()
                if pool is not None:
                    pool.shutdown(wait=True)
                if sender:sender.join()  # Release the worker lock only after SMTP and runs stop.
