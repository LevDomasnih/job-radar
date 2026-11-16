import fcntl
import os
import signal
import sqlite3
import threading
import time
from pathlib import Path

from job_radar.platform.security import Vault
from job_radar.platform import mail, email_verification, email_digests, scheduling, unsubscribe
from job_radar.platform import password_recovery, account_deletion, cv
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from job_radar.storage.repository import now


def mail_cycle(store,vault,config,stopping):
    with store.db:
        store.db.execute('UPDATE mail_state SET heartbeat=? WHERE id=1',(time.time(),))
    def deliver(config,row):
        row=dict(row)
        row['unsubscribe_url']=unsubscribe.link(vault,row['user_id'],row['recipient'],config.origin)
        return mail.send(config,row)
    processed=email_verification.process_one(store,vault,config,send_mail=deliver)
    if not stopping.is_set():
        processed=password_recovery.process_one(store,vault,config,send_mail=deliver) or processed
    if not stopping.is_set():
        processed=mail.process_one(store,config,send_mail=deliver) or processed
    if not stopping.is_set():
        processed=email_digests.process_one(store,config,send_mail=deliver) or processed
    return processed


def mail_loop(db_path,key_path,config,stopping,send_lock):
    """One mail sender, independent of long paid job runs; owns its connection."""
    with Store(db_path) as store:
        vault=Vault(key_path)
        while not stopping.is_set():
            try:
                with send_lock:
                    processed=mail_cycle(store,vault,config,stopping)
            except sqlite3.Error:
                # A failed checkpoint after SMTP may have sent the message.
                # Mark that outcome uncertain, never replay a claimed message.
                try:
                    mail.recover(store)
                    email_verification.recover(store)
                    email_digests.recover(store)
                    password_recovery.recover(store)
                except sqlite3.Error:
                    pass
                processed=False
            if not processed:stopping.wait(2)


def worker(db_path, key_path, search_config="config/searches.yaml", once=False):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with open(str(db_path) + ".worker.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A worker already owns this database") from None
        with Store(db_path) as initial:
            if not Path(key_path).exists() and (initial.db.execute("SELECT 1 FROM user_secrets LIMIT 1").fetchone()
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
            # Owning the file lock proves the previous worker is gone. Never replay ambiguous paid requests.
            with store.db:
                store.db.execute("UPDATE app_runs SET status='interrupted',ended_at=?,error='Worker restarted; completed assessments and cost reservations were retained.' WHERE status IN ('running','cancel_requested')", (now(),))
                store.db.execute("UPDATE deliveries SET status='uncertain',updated_at=? WHERE status='sending'", (now(),))
                store.db.execute("UPDATE company_research_attempts SET status='interrupted',ended_at=?,error='Worker restarted; research was not replayed.' WHERE status='running'", (now(),))
            sender=None
            if not once:
                sender=threading.Thread(target=mail_loop,args=(db_path,key_path,mail_config,mail_stopping,send_lock),name='job-radar-mail',daemon=True)
                sender.start()
            try:
                while not stopping:
                    if sender and not sender.is_alive():
                        raise RuntimeError("Email sender stopped; worker restart required")
                    with store.db:
                        store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (time.time(),))
                    if once:mail_cycle(store,vault,mail_config,mail_stopping)
                    if stopping:break
                    # Cancellation can invalidate a claimed proof during SMTP.
                    # Never erase its owner until the sender has returned too.
                    if send_lock.acquire(blocking=False):
                        try:account_deletion.purge_one(store)
                        finally:send_lock.release()
                    scheduling.tick(store)
                    run = store.claim()
                    if run:
                        execute_run(store, vault, run, search_config)
                    elif once:
                        return
                    else:
                        mail_stopping.wait(2)
                    if once:
                        return
            finally:
                mail_stopping.set()
                if sender:sender.join()  # Release the worker lock only after SMTP stops.
