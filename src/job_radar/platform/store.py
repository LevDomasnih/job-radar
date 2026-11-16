import json
import sqlite3
import secrets
import time
import uuid
from datetime import UTC, datetime

from job_radar.platform.models import Settings
from job_radar.platform.provider_protocol import Diagnostic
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
        from job_radar.platform.sessions import lookup
        return lookup(self, token)

    def bootstrap_invite(self,email: str):
        email=email.strip().lower()
        if not 3<=len(email)<=254 or '@' not in email or any(c.isspace() for c in email):
            raise ValueError('Enter a valid email address')
        token=secrets.token_urlsafe(32)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute('SELECT 1 FROM users WHERE is_admin=1 LIMIT 1').fetchone():
                raise ValueError('Initial setup is available only before the first administrator exists')
            self.db.execute('UPDATE bootstrap_invitations SET used_at=? WHERE used_at IS NULL',(now(),))
            self.db.execute('INSERT INTO bootstrap_invitations VALUES (?,?,?,NULL)',(digest(token),email,time.time()+86400))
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

    def enqueue(self, user_id: str, mode: str, target_job_id: int | None = None, retry_delivery_id: int | None = None, accept_duplicate: bool = False, target_company_id: int | None = None, retry_ai: bool = False):
        if mode not in {"evaluate", "collect", "pipeline", "notify"}:
            raise ValueError("Unknown run mode")
        if target_company_id is not None:
            raise ValueError("Company research has been retired")
        if retry_ai and (mode!="evaluate" or target_job_id is None):
            raise ValueError("AI retry confirmation requires a single vacancy")
        run_id = str(uuid.uuid4())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            owner=self.db.execute('SELECT active,approval_status FROM users WHERE id=?',(user_id,)).fetchone()
            if not owner or not owner['active'] or owner['approval_status']!='approved':
                raise ValueError('Account access is inactive.')
            from .profile import needs_cv
            if mode != 'notify' and needs_cv(self.settings(user_id)):
                raise ValueError('Upload a CV and describe the roles you want before starting a run.')
            if retry_delivery_id is not None:
                delivery = self.db.execute("SELECT d.status,r.status AS run_status FROM deliveries d JOIN app_runs r ON r.id=d.run_id WHERE d.id=? AND d.user_id=?", (retry_delivery_id, user_id)).fetchone()
                allowed = {"failed", "queued", "uncertain"} if accept_duplicate else {"failed", "queued"}
                if mode != "notify" or not delivery or delivery["status"] not in allowed or delivery["run_status"] in {"queued", "running", "cancel_requested"}:
                    raise ValueError("Invalid delivery retry")
            active = self.db.execute("SELECT 1 FROM app_runs WHERE user_id=? AND status IN ('queued','running','cancel_requested')", (user_id,)).fetchone()
            if active:
                raise ValueError("An active run is already queued for your account")
            if retry_delivery_id is not None:
                self.db.execute("UPDATE deliveries SET status='queued',updated_at=? WHERE id=? AND user_id=?", (now(), retry_delivery_id, user_id))
            self.db.execute("INSERT INTO app_runs (id,user_id,mode,settings_json,target_job_id,created_at,retry_delivery_id,target_company_id) VALUES (?,?,?,?,?,?,?,?)", (run_id, user_id, mode, self.settings(user_id).model_dump_json(), target_job_id, now(), retry_delivery_id, target_company_id))
            if retry_ai:
                self.db.execute('UPDATE app_runs SET retry_ai=1 WHERE id=? AND user_id=?',(run_id,user_id))
        return run_id

    def save_run_result(self, user_id, run_id, job_id, snapshot, replace=True):
        with self.db:
            if not self.db.execute("SELECT 1 FROM app_runs WHERE id=? AND user_id=?", (run_id, user_id)).fetchone():
                raise ValueError("Run not found")
            conflict = "DO UPDATE SET snapshot_json=excluded.snapshot_json" if replace else "DO NOTHING"
            self.db.execute("INSERT INTO run_results VALUES (?,?,?) ON CONFLICT(run_id,job_id) " + conflict,
                            (run_id, job_id, json.dumps(snapshot)))

    def run_results(self, user_id, run_id):
        return [json.loads(r[0]) for r in self.db.execute("""SELECT x.snapshot_json FROM run_results x JOIN app_runs r ON r.id=x.run_id
            WHERE r.user_id=? AND x.run_id=? ORDER BY x.job_id""", (user_id, run_id))]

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

    def reserve(self, user_id: str, run_id: str, provider: str, amount: float, settings: Settings, *, attempt=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            active = self.db.execute("SELECT u.active,r.status,u.approval_status FROM users u JOIN app_runs r ON r.user_id=u.id WHERE u.id=? AND r.id=?", (user_id, run_id)).fetchone()
            if not active or not active[0] or active[2]!='approved' or active[1] not in {"queued", "running"}:
                return None
            spent = self.db.execute("SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0) FROM usage_ledger WHERE user_id=? AND run_id=?", (user_id, run_id)).fetchone()[0]
            # Respect reductions made after this run was queued, too.
            current = self.settings(user_id)
            if provider.startswith("company:"):
                return None
            if spent + amount > min(settings.run_budget, current.run_budget) or self.spending(user_id) + amount > min(settings.monthly_budget, current.monthly_budget):
                return None
            if attempt:
                from job_radar.platform.attempts import reason, RetryBlocked
                job_id, stage, key = attempt
                blocked=reason(self,user_id,job_id,stage,key,run_id=run_id)
                if blocked:raise RetryBlocked(blocked)
            ledger=self.db.execute("INSERT INTO usage_ledger (user_id,run_id,provider,reserved_usd,created_at) VALUES (?,?,?,?,?)", (user_id, run_id, provider, amount, now())).lastrowid
            if attempt:
                self.db.execute('INSERT INTO ai_attempts VALUES (?,?,?,?,?,?)',(ledger,user_id,job_id,stage,key,now()))
            return ledger

    def settle(self, ledger_id: int, cost: float | None, input_tokens: int | None, output_tokens: int | None, status="complete"):
        with self.db:
            self.db.execute("UPDATE usage_ledger SET charged_usd=?,input_tokens=?,output_tokens=?,status=? WHERE id=?", (cost, input_tokens, output_tokens, status, ledger_id))

    def provider_diagnostic(self, user_id, run_id, ledger_id, diagnostic):
        data = Diagnostic.model_validate(diagnostic)
        with self.db:
            self.db.execute('UPDATE usage_ledger SET diagnostics_json=? WHERE id=? AND user_id=? AND run_id=?',
                            (data.model_dump_json(exclude_none=True), ledger_id, user_id, run_id))

    def provider_diagnostics(self, user_id, run_id):
        rows = self.db.execute('''SELECT provider,charged_usd,reserved_usd,diagnostics_json FROM usage_ledger
            WHERE user_id=? AND run_id=? ORDER BY id DESC LIMIT 100''', (user_id, run_id))
        results = []
        for row in rows:
            if row['diagnostics_json'] == '{}':
                continue
            results.append(dict(row) | {'diagnostic': Diagnostic.model_validate_json(row['diagnostics_json']).model_dump()})
        return list(reversed(results))

    def company_sources(self, user_id: str, company: str, job_id=None):
        from job_radar.platform.companies import evidence_sources, for_job
        entity = for_job(self, user_id, {"id": job_id, "company": company})
        name = entity["source_name"] if entity else company
        source_name = company if not entity or not entity["linked"] else name
        private = [dict(r) for r in self.db.execute("SELECT id,text,source_url,observed_at FROM company_evidence WHERE user_id=? AND company IN (?,?) ORDER BY id", (user_id, name, source_name))]
        evidence = evidence_sources(self, user_id, entity['id'], entity['product_id']) if entity else []
        return self.source_context(entity, company, private, evidence)

    @staticmethod
    def source_context(entity, company, private, evidence):
        name = entity['source_name'] if entity else company
        identity = []
        if entity and (entity["linked"] or entity["website"] or entity["source_name"] != company):
            identity = [{"id": f"eidentity{entity['id']}", "text": json.dumps({"employer_name": name, "source_employer": company,
                         "association": "Selected by this user" if entity["linked"] else "Source employer identity", "selected_product_id": entity["product_id"],
                         "identity_status": entity["identity_status"], "parent_company_id": entity["parent_id"], "warning": "Identity context only; do not inherit parent workplace claims or infer this vacancy's eligibility."}),
                         "source_url": entity["website"] or "", "observed_at": "Identity association", "kind": "Employer identity context"}]
        return (identity + private[:10] + evidence if entity else private)[:24]

    def latest_evaluation(self, user_id: str, job_id: int):
        row = self.db.execute("SELECT * FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC LIMIT 1", (user_id, job_id)).fetchone()
        return dict(row) if row else None
