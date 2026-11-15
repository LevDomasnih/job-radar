import json
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from job_radar.models import Classification


def now() -> str:
    return datetime.now(UTC).isoformat()


class Repository:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        try:
            if str(path) != ':memory:':
                for private in (Path(path),Path(str(path)+'-wal'),Path(str(path)+'-shm')):
                    try:
                        os.chmod(private,0o600,follow_symlinks=False)
                    except FileNotFoundError:
                        pass
            self.db.execute("PRAGMA foreign_keys=ON")
            # A DELETE -> WAL transition can return SQLITE_BUSY immediately
            # when web and worker open a restored/legacy database together.
            # Retry only this idempotent local setup, never external work.
            deadline = time.monotonic() + 2
            while True:
                remaining_ms = int((deadline - time.monotonic()) * 1000)
                if remaining_ms <= 0:
                    raise sqlite3.OperationalError("Database journal initialization timed out")
                # Bound the native busy handler too: execute() itself can
                # otherwise block for the connection's normal 30 seconds.
                self.db.execute(f"PRAGMA busy_timeout={remaining_ms}")
                try:
                    self.db.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as exc:
                    code = getattr(exc, "sqlite_errorcode", 0) & 255
                    if code not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED} or time.monotonic() >= deadline:
                        raise
                    time.sleep(.02)
            self.db.execute("PRAGMA busy_timeout=30000")
            self.migrate()
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    def migrate(self):
        try:
            applied = {r[0] for r in self.db.execute('SELECT version FROM schema_migrations')}
        except sqlite3.OperationalError as exc:
            if str(exc) != 'no such table: schema_migrations':
                raise
            self.db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
            self.db.commit()
            applied = set()
        for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            if migration.name in applied:
                continue
            # Web and worker can start together. Recheck while holding the write lock.
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                if self.db.execute("SELECT 1 FROM schema_migrations WHERE version=?", (migration.name,)).fetchone():
                    continue
                statement = ""
                for line in migration.read_text().splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        self.db.execute(statement)
                        statement = ""
                if statement.strip():
                    raise ValueError(f"Incomplete migration: {migration.name}")
                self.db.execute("INSERT INTO schema_migrations VALUES (?,?)", (migration.name, now()))

    def search(self, search):
        self.db.execute("""INSERT INTO searches (id,name,geography,config_json,updated_at) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            name=excluded.name, geography=excluded.geography, config_json=excluded.config_json,
            updated_at=excluded.updated_at""",
                        (search.id, search.name, search.geography, search.model_dump_json(), now()))

    def upsert(self, row: dict, search_id: str) -> tuple[int, str]:
        self.db.execute("INSERT OR IGNORE INTO companies (source_name,updated_at) VALUES (?,?)", (row["company"], now()))
        timestamp = now()
        existing = self.db.execute("SELECT id,content_hash FROM jobs WHERE public_slug=?", (row["public_slug"],)).fetchone()
        if existing is None:
            values = dict(row, first_seen_at=timestamp, last_seen_at=timestamp, last_updated_at=timestamp)
            keys = list(values)
            cursor = self.db.execute(f"INSERT INTO jobs ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})", tuple(values.values()))
            job_id, outcome = cursor.lastrowid, "new"
        else:
            job_id = existing["id"]
            outcome = "duplicate" if existing["content_hash"] == row["content_hash"] else "updated"
            values = dict(row, last_seen_at=timestamp)
            if outcome == "updated":
                values["last_updated_at"] = timestamp
            self.db.execute(f"UPDATE jobs SET {','.join(k+'=?' for k in values)} WHERE id=?", (*values.values(), job_id))
        self.db.execute("""INSERT INTO job_search_matches VALUES (?,?,?,?)
            ON CONFLICT(job_id,search_id) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
                        (job_id, search_id, timestamp, timestamp))
        return job_id, outcome

    def save_classification(self, job_id: int, result: Classification):
        values = result.model_dump()
        for key in ("specializations", "reasons", "evidence"):
            values[key] = json.dumps(values[key], ensure_ascii=False)
        values.update(job_id=job_id, classified_at=now())
        keys = list(values)
        self.db.execute(f"""INSERT INTO job_classifications ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})
            ON CONFLICT(job_id,classifier_version) DO UPDATE SET
            {','.join(k+'=excluded.'+k for k in keys if k not in {'job_id','classifier_version'})}""", tuple(values.values()))

    def jobs(self, role: str | None = None) -> list[dict]:
        query = """SELECT j.*, c.role, c.specializations, c.geography, c.opportunity, c.relevance,
                   c.reasons, c.evidence, c.score, c.classifier_version
                   FROM jobs j JOIN current_classifications c ON j.id=c.job_id"""
        if role:
            query += " WHERE c.role=?"
        query += " ORDER BY c.score DESC,j.public_slug"
        return [dict(r) for r in self.db.execute(query, (role,) if role else ())]

    def backup(self, destination: str | Path):
        if Path(destination).exists():
            raise ValueError("backup destination already exists; choose a new path")
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(destination) as target:
            self.db.backup(target)
