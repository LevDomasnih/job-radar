import json
import os
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from contextlib import contextmanager

from job_radar.models import Classification

_INIT_LOCK = threading.Lock()
_INITIALIZED_DBS: set[tuple[str, int, int, frozenset[str]]] = set()


def now() -> str:
    return datetime.now(UTC).isoformat()


def month_bounds(dt: datetime | None = None) -> tuple[str, str]:
    """Return [start, next_start) ISO date strings for sargable month range queries."""
    current = (dt or datetime.now(UTC)).astimezone(UTC)
    start = f"{current.year:04d}-{current.month:02d}-01"
    if current.month == 12:
        end = f"{current.year + 1:04d}-01-01"
    else:
        end = f"{current.year:04d}-{current.month + 1:02d}-01"
    return start, end


def day_bounds(dt: datetime | None = None) -> tuple[str, str]:
    """Return [start, next_start) ISO date strings for sargable UTC day range queries."""
    current = (dt or datetime.now(UTC)).astimezone(UTC)
    start_dt = datetime(current.year, current.month, current.day, tzinfo=UTC)
    end_dt = start_dt + timedelta(days=1)
    return start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d")


def _db_identity(path: str | Path, known: frozenset[str]) -> tuple[str, int, int, frozenset[str]] | None:
    if str(path) == ":memory:":
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (str(Path(path).resolve()), st.st_dev, st.st_ino, known)


class Repository:
    def __init__(self, path: str | Path, *, readonly: bool = False):
        self.path = str(path)
        self.readonly = bool(readonly)
        if self.readonly:
            if str(path) == ":memory:":
                self.db = sqlite3.connect(":memory:", timeout=30)
            else:
                resolved = Path(path).resolve()
                if not resolved.is_file():
                    raise FileNotFoundError("Database not found; pass --db or set JOB_RADAR_DB.")
                self.db = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True, timeout=30)
            self.db.row_factory = sqlite3.Row
            try:
                self.db.execute("PRAGMA query_only=ON")
                self.db.execute("PRAGMA busy_timeout=5000")
                self.db.execute("PRAGMA temp_store=MEMORY")
                self.db.execute("PRAGMA cache_size=-4000")
                if str(path) != ":memory:":
                    self._verify_schema_readonly()
            except BaseException:
                self.db.close()
                raise
            return
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.execute("PRAGMA temp_store=MEMORY")
            self.db.execute("PRAGMA cache_size=-4000")
            known = frozenset(p.name for p in Path(__file__).with_name('migrations').glob('*.sql'))
            ident = _db_identity(path, known)
            with _INIT_LOCK:
                already_init = ident is not None and ident in _INITIALIZED_DBS
            fast_ok = False
            if already_init and str(self.db.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal":
                try:
                    applied_count = self.db.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]
                    fast_ok = applied_count == len(known)
                except sqlite3.OperationalError:
                    fast_ok = False
            if fast_ok:
                self.db.execute("PRAGMA busy_timeout=30000")
            else:
                if str(path) != ':memory:':
                    for private in (Path(path),Path(str(path)+'-wal'),Path(str(path)+'-shm')):
                        try:
                            os.chmod(private,0o600,follow_symlinks=False)
                        except FileNotFoundError:
                            pass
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
                ident = _db_identity(path, known)
                if ident is not None:
                    with _INIT_LOCK:
                        if len(_INITIALIZED_DBS) > 256:
                            _INITIALIZED_DBS.clear()
                        _INITIALIZED_DBS.add(ident)
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    @contextmanager
    def transaction(self, *, write=True):
        """The outer operation owns commit/rollback; helpers join its transaction.

        A nested failure must propagate to that operation. This deliberately does
        not provide savepoints or commit unrelated caller work.
        """
        if self.db.in_transaction:
            yield self.db
            return
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            yield self.db
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def _verify_schema_readonly(self):
        known = {p.name for p in Path(__file__).with_name('migrations').glob('*.sql')}
        has_table = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if not has_table:
            raise ValueError('Unsupported database schema. Run migrations before opening read-only.')
        applied = {r[0] for r in self.db.execute('SELECT version FROM schema_migrations')}
        if applied != known:
            raise ValueError('Database schema does not match this release. Run migrations before opening read-only.')

    def migrate(self):
        migrations = sorted(Path(__file__).with_name('migrations').glob('*.sql'))
        known = {p.name for p in migrations}
        # Ordinary reads must not wait for an unrelated writer. Initialization
        # rechecks below under the write lock when schema work is needed.
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone():
            applied = {r[0] for r in self.db.execute('SELECT version FROM schema_migrations')}
            if applied == known:
                return
        with self.transaction():
            tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if tables and 'schema_migrations' not in tables:
                raise ValueError('Unsupported database schema. Export it with the previous release or explicitly reset branch development data; see docs/adr/refactoring-plan.md.')
            self.db.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)')
            applied = {r[0] for r in self.db.execute('SELECT version FROM schema_migrations')}
            if applied - known or (tables - {'schema_migrations'} and not applied):
                raise ValueError('Unsupported pre-baseline database. Export it with the previous release or explicitly reset branch development data; see docs/adr/refactoring-plan.md.')
            for migration in migrations:
                if migration.name in applied:
                    continue
                statement = ''
                for line in migration.read_text().splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        self.db.execute(statement)
                        statement = ''
                if statement.strip():
                    raise ValueError(f'Incomplete migration: {migration.name}')
                self.db.execute('INSERT INTO schema_migrations VALUES (?,?)', (migration.name, now()))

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
        destination = Path(destination)
        missing = []
        parent = destination.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for directory in reversed(missing):
            directory.mkdir(mode=0o700, exist_ok=True)
        try:
            fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise ValueError("backup destination already exists; choose a new path") from None
        with os.fdopen(fd, 'wb'):
            pass
        target = sqlite3.connect(destination)
        try:
            with target:
                self.db.backup(target)
        finally:
            target.close()
