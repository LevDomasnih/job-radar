import json

from job_radar.filtering.classifier import classify
from job_radar.ingestion.normalize import normalize
from job_radar.models import WireJob
from job_radar.storage.repository import Repository


def test_repeated_upsert_deduplication_and_associations(repo, row):
    with repo.db:
        identity, outcome = repo.upsert(row, "S01")
        before = dict(repo.db.execute("SELECT * FROM jobs").fetchone())
        identity2, outcome2 = repo.upsert(row, "S01")
        identity3, outcome3 = repo.upsert(row, "S02")
    after = dict(repo.db.execute("SELECT * FROM jobs").fetchone())
    assert identity == identity2 == identity3
    assert [outcome, outcome2, outcome3] == ["new", "duplicate", "duplicate"]
    assert repo.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
    assert repo.db.execute("SELECT COUNT(*) FROM job_search_matches").fetchone()[0] == 2
    assert before["first_seen_at"] == after["first_seen_at"]
    assert before["last_updated_at"] == after["last_updated_at"]
    assert after["last_seen_at"] >= before["last_seen_at"]


def test_material_update_preserves_first_seen(repo, row, payload):
    identity, _ = repo.upsert(row, "S01")
    before = dict(repo.db.execute("SELECT * FROM jobs").fetchone())
    payload["description"] = "A material change to backend architecture responsibilities"
    changed = normalize(WireJob.model_validate(payload), payload)
    assert repo.upsert(changed, "S01") == (identity, "updated")
    after = dict(repo.db.execute("SELECT * FROM jobs").fetchone())
    assert after["description"] == payload["description"]
    assert after["first_seen_at"] == before["first_seen_at"]
    assert after["last_updated_at"] >= before["last_updated_at"]
    assert json.loads(after["raw_payload"])["description"] == payload["description"]


def test_counters_do_not_trigger_content_update(payload):
    before = normalize(WireJob.model_validate(payload), payload)
    payload.update(view_count=100, last_seen_at="2026-11-07T00:00:00Z", updated_at="2026-11-07T00:00:00Z")
    after = normalize(WireJob.model_validate(payload), payload)
    assert before["content_hash"] == after["content_hash"]


def test_distinct_vacancies_not_merged(repo, row):
    repo.upsert(row, "S01")
    repo.upsert(dict(row, public_slug="another-posting"), "S01")
    assert repo.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 2


def test_reclassification_keeps_versions(repo, row):
    identity, _ = repo.upsert(row, "S01")
    result = classify(row)
    repo.save_classification(identity, result)
    result.classifier_version = "2.0.0"
    result.relevance = "possibly_relevant"
    repo.save_classification(identity, result)
    assert repo.jobs()[0]["classifier_version"] == "2.0.0"
    assert repo.jobs()[0]["relevance"] == "possibly_relevant"
    assert repo.db.execute("SELECT COUNT(*) FROM job_classifications").fetchone()[0] == 2


def test_migrations_and_backup_reopen(repo, row, tmp_path):
    repo.upsert(row, "S01")
    repo.db.commit()
    destination = tmp_path / "backup.sqlite3"
    repo.backup(destination)
    with Repository(destination) as restored:
        assert restored.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert restored.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
        assert {r[0] for r in restored.db.execute("SELECT version FROM schema_migrations")} == {"001_initial.sql", "002_dashboard.sql", "003_openrouter_only.sql", "004_run_results.sql", "005_telegram_commands.sql", "006_company_library.sql", "007_company_research_version.sql", "008_company_source_checks.sql", "009_company_source_context.sql", "010_provider_diagnostics.sql", "011_research_excerpts.sql", "012_product_source_context.sql", "013_retire_company_research.sql", "014_company_marks.sql", "015_application_states.sql", "016_everyday_workflows.sql", "017_google_accounts.sql", "018_approval_email.sql", "019_single_salary_target.sql", "020_email_verification.sql", "021_posting_based_ranking.sql", "022_email_job_digests.sql", "023_pipeline_schedules.sql", "024_admin_operations.sql", "025_application_tracker.sql", "026_personal_searches_and_recovery.sql", "027_reliable_discovery_and_presets.sql", "028_simple_company_notes.sql", "029_search_suggestions.sql", "030_search_and_filtering_notes.sql", "031_private_cv.sql", "032_known_evidence_ranking.sql"}


def test_parallel_journal_initialization_and_migrations_preserve_existing_data(tmp_path):
    import sqlite3
    import threading
    from concurrent.futures import ThreadPoolExecutor
    for trial in range(5):
        path = tmp_path / f'concurrent-{trial}.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE preserved_marker (value TEXT)')
            db.execute("INSERT INTO preserved_marker VALUES ('preserve existing data')")
        barrier = threading.Barrier(8)
        def start(_):
            barrier.wait(timeout=10)
            with Repository(path) as repo:
                assert repo.db.execute('SELECT value FROM preserved_marker').fetchone()[0] == 'preserve existing data'
                assert repo.db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
                assert repo.db.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0] == 32
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(start, range(8)))
        with Repository(path) as repo:
            assert repo.db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_cli_reprocesses_changed_rules_without_api(repo, row, monkeypatch):
    from job_radar import cli
    identity, _ = repo.upsert(row, "S01")
    repo.save_classification(identity, classify(row))
    repo.db.commit()
    db_path = repo.db.execute("PRAGMA database_list").fetchone()[2]
    def revised_rules(job, profile):
        result = classify(job, profile)
        result.classifier_version = "future-rule-test"
        result.relevance = "possibly_relevant"
        result.reasons.append("new_evidence_requirement")
        return result
    def no_network(*args, **kwargs):
        raise AssertionError("reclassification must not create an API client")
    monkeypatch.setattr(cli, "classify", revised_rules)
    monkeypatch.setattr(cli, "FreehireClient", no_network)
    assert cli.main(["--db", db_path, "classify"]) == 0
    assert repo.jobs()[0]["classifier_version"] == "future-rule-test"
    assert repo.jobs()[0]["raw_payload"] == row["raw_payload"]
    assert repo.db.execute("SELECT COUNT(*) FROM job_classifications").fetchone()[0] == 2


def test_wal_setup_obeys_deadline_under_real_read_lock_and_restores_busy_timeout(tmp_path):
    import sqlite3
    import threading
    import time
    import pytest
    path = tmp_path / 'read-locked.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE preserved_marker (value INTEGER)')
        db.execute('INSERT INTO preserved_marker VALUES (1)')
    ready, release = threading.Event(), threading.Event()
    def hold():
        with sqlite3.connect(path) as db:
            db.execute('BEGIN')
            db.execute('SELECT * FROM preserved_marker').fetchall()
            ready.set()
            release.wait(4)
            db.rollback()
    thread = threading.Thread(target=hold)
    thread.start()
    assert ready.wait(2)
    started = time.monotonic()
    try:
        with pytest.raises(sqlite3.OperationalError):
            Repository(path)
        assert time.monotonic() - started < 2.5
    finally:
        release.set()
        thread.join()
    with Repository(path) as repo:
        assert repo.db.execute('PRAGMA busy_timeout').fetchone()[0] == 30000
        assert repo.db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
        assert repo.db.execute('SELECT value FROM preserved_marker').fetchone()[0] == 1
