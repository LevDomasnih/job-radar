import fcntl
import os
import signal
import time
from pathlib import Path

from job_radar.platform.security import Vault
from job_radar.platform import mail
from job_radar.platform.service import execute_run
from job_radar.platform.store import Store
from job_radar.storage.repository import now


def worker(db_path, key_path, search_config="config/searches.yaml", once=False):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with open(str(db_path) + ".worker.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A worker already owns this database") from None
        with Store(db_path) as initial:
            if not Path(key_path).exists() and initial.db.execute("SELECT 1 FROM user_secrets LIMIT 1").fetchone():
                raise ValueError("Master key is missing for existing credentials; restore it from backup")
            vault = Vault(key_path)
        stopping = False

        def stop(*_):
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        with Store(db_path) as store:
            mail_config=mail.configuration(store)
            mail.recover(store)
            # Owning the file lock proves the previous worker is gone. Never replay ambiguous paid requests.
            with store.db:
                store.db.execute("UPDATE app_runs SET status='interrupted',ended_at=?,error='Worker restarted; completed assessments and cost reservations were retained.' WHERE status IN ('running','cancel_requested')", (now(),))
                store.db.execute("UPDATE deliveries SET status='uncertain',updated_at=? WHERE status='sending'", (now(),))
                store.db.execute("UPDATE company_research_attempts SET status='interrupted',ended_at=?,error='Worker restarted; research was not replayed.' WHERE status='running'", (now(),))
            while not stopping:
                with store.db:
                    store.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (time.time(),))
                    store.db.execute('UPDATE mail_state SET heartbeat=? WHERE id=1',(time.time(),))
                mail.process_one(store,mail_config)
                if stopping:break
                run = store.claim()
                if run:
                    execute_run(store, vault, run, search_config)
                elif once:
                    return
                else:
                    time.sleep(2)
                if once:
                    return
