import json
import sqlite3
import secrets
import time
import uuid
from datetime import UTC, datetime

from job_radar.platform.models import Settings
from job_radar.platform.security import digest, password_hash
from job_radar.storage.repository import Repository, now


class Store(Repository):
    def settings(self, user_id: str) -> Settings:
        row = self.db.execute("SELECT settings_json FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
        return Settings.model_validate_json(row[0]) if row else Settings()

    def save_settings(self, user_id: str, settings: Settings):
        with self.db:
            self.db.execute("INSERT INTO user_settings VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET settings_json=excluded.settings_json,updated_at=excluded.updated_at",
                            (user_id, settings.model_dump_json(), now()))

    def create_user(self, email: str, password: str, admin: bool = False) -> str:
        email = email.strip().lower()
        if not 3 <= len(email) <= 254 or "@" not in email or any(c.isspace() for c in email):
            raise ValueError("Enter a valid email address")
        encoded = password_hash(password)
        user_id = str(uuid.uuid4())
        try:
            with self.db:
                self.db.execute("INSERT INTO users (id,email,password_hash,is_admin,created_at) VALUES (?,?,?,?,?)", (user_id, email, encoded, int(admin), now()))
                self.db.execute("INSERT INTO user_settings VALUES (?,?,?)", (user_id, Settings().model_dump_json(), now()))
        except sqlite3.IntegrityError:
            raise ValueError("An account already exists for this email") from None
        return user_id

    def session(self, token: str):
        row = self.db.execute("""SELECT u.id,u.email,u.is_admin,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""", (digest(token), time.time())).fetchone()
        return dict(row) if row else None

    def invite(self, user_id: str, email: str):
        email = email.strip().lower()
        if "@" not in email or len(email) > 254:
            raise ValueError("Enter a valid email")
        token = secrets.token_urlsafe(32)
        with self.db:
            self.db.execute("INSERT INTO invitations VALUES (?,?,?,?,NULL)", (digest(token), email, time.time() + 86400, user_id))
        return token

    def secret_status(self, user_id: str):
        return {row["kind"]: row["updated_at"] for row in self.db.execute("SELECT kind,updated_at FROM user_secrets WHERE user_id=?", (user_id,))}

    def secret(self, user_id: str, kind: str, vault):
        row = self.db.execute("SELECT ciphertext FROM user_secrets WHERE user_id=? AND kind=?", (user_id, kind)).fetchone()
        return vault.decrypt(user_id, kind, row[0]) if row else None

    def save_secret(self, user_id: str, kind: str, value: str, vault):
        encrypted = vault.encrypt(user_id, kind, value)
        with self.db:
            self.db.execute("INSERT INTO user_secrets VALUES (?,?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET ciphertext=excluded.ciphertext,updated_at=excluded.updated_at", (user_id, kind, encrypted, now()))

    def enqueue(self, user_id: str, mode: str, target_job_id: int | None = None):
        if mode not in {"evaluate", "collect", "pipeline", "notify"}:
            raise ValueError("Unknown run mode")
        run_id = str(uuid.uuid4())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            active = self.db.execute("SELECT 1 FROM app_runs WHERE user_id=? AND status IN ('queued','running')", (user_id,)).fetchone()
            if active:
                raise ValueError("An active run is already queued for your account")
            self.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,target_job_id,created_at) VALUES (?,?,?,?,?,?)", (run_id, user_id, mode, self.settings(user_id).model_dump_json(), target_job_id, now()))
        return run_id

    def claim(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT * FROM app_runs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:
                return None
            self.db.execute("UPDATE app_runs SET status='running',started_at=?,heartbeat=? WHERE id=?", (now(), time.time(), row["id"]))
        return dict(row)

    def progress(self, run_id: str, progress: dict):
        with self.db:
            self.db.execute("UPDATE app_runs SET progress_json=?,heartbeat=? WHERE id=? AND status='running'", (json.dumps(progress), time.time(), run_id))
            self.db.execute("INSERT INTO worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat", (time.time(),))

    def spending(self, user_id: str):
        month = datetime.now(UTC).strftime("%Y-%m")
        return self.db.execute("SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0) FROM usage_ledger WHERE user_id=? AND substr(created_at,1,7)=?", (user_id, month)).fetchone()[0]

    def reserve(self, user_id: str, run_id: str, provider: str, amount: float, settings: Settings):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            spent = self.db.execute("SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0) FROM usage_ledger WHERE user_id=? AND run_id=?", (user_id, run_id)).fetchone()[0]
            # Respect reductions made after this run was queued, too.
            current = self.settings(user_id)
            if spent + amount > min(settings.run_budget, current.run_budget) or self.spending(user_id) + amount > min(settings.monthly_budget, current.monthly_budget):
                return None
            return self.db.execute("INSERT INTO usage_ledger (user_id,run_id,provider,reserved_usd,created_at) VALUES (?,?,?,?,?)", (user_id, run_id, provider, amount, now())).lastrowid

    def settle(self, ledger_id: int, cost: float | None, input_tokens: int | None, output_tokens: int | None, status="complete"):
        with self.db:
            self.db.execute("UPDATE usage_ledger SET charged_usd=?,input_tokens=?,output_tokens=?,status=? WHERE id=?", (cost, input_tokens, output_tokens, status, ledger_id))

    def company_sources(self, user_id: str, company: str):
        return [dict(r) for r in self.db.execute("SELECT id,text,source_url,observed_at FROM company_evidence WHERE user_id=? AND company=? ORDER BY id", (user_id, company))]

    def latest_evaluation(self, user_id: str, job_id: int):
        row = self.db.execute("SELECT * FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC LIMIT 1", (user_id, job_id)).fetchone()
        return dict(row) if row else None
