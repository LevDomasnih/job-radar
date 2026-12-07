import json
import os
import stat

import pytest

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


def test_freehire_apply_url_and_slug_fallback_preserve_content_hash(payload):
    from job_radar.platform.results import posting_url

    empty_url = payload | {"url": "", "apply_url": "https://freehire.me/api/v1/go/senior-backend-berlin?src=web"}
    normalized = normalize(WireJob.model_validate(empty_url), empty_url)
    assert normalized["original_url"] == "https://freehire.me/api/v1/go/senior-backend-berlin?src=web"

    # Legacy hash computed before apply_url support (when original_url was "") must match.
    without_apply = payload | {"url": ""}
    normalized_fallback = normalize(WireJob.model_validate(without_apply), without_apply)
    assert normalized_fallback["original_url"] == f"https://freehire.me/api/v1/go/{payload['public_slug']}?src=web"
    assert normalized["content_hash"] == normalized_fallback["content_hash"]

    # Existing DB rows with empty original_url still resolve via Freehire slug or raw_payload.
    legacy_row = {
        "source": "freehire",
        "public_slug": "senior-backend-berlin",
        "original_url": "",
        "raw_payload": json.dumps({"apply_url": "https://freehire.me/api/v1/go/custom-slug?src=web"}),
    }
    assert posting_url(legacy_row) == "https://freehire.me/api/v1/go/custom-slug?src=web"
    assert posting_url({"source": "freehire", "public_slug": "senior-backend-berlin", "original_url": ""}) == (
        "https://freehire.me/api/v1/go/senior-backend-berlin?src=web"
    )
    # Direct-apply Freehire jobs have no url/apply_url and must point to /jobs/<slug>.
    direct_payload = payload | {"url": "", "direct_apply": True}
    normalized_direct = normalize(WireJob.model_validate(direct_payload), direct_payload)
    assert normalized_direct["original_url"] == f"https://freehire.me/jobs/{payload['public_slug']}"
    assert normalized_direct["content_hash"] == normalized["content_hash"]
    assert posting_url({
        "source": "freehire",
        "public_slug": "direct-role-abc",
        "original_url": "",
        "raw_payload": json.dumps({"direct_apply": True}),
    }) == "https://freehire.me/jobs/direct-role-abc"

    # Unsafe explicit URLs remain rejected instead of silently falling back.
    assert posting_url({"source": "freehire", "public_slug": "senior-backend-berlin", "original_url": "javascript:alert(1)"}) is None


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




def test_backup_is_private_and_never_replaces_existing_paths(repo, tmp_path):
    destination = tmp_path / 'private' / 'nested' / 'backup.sqlite3'
    previous = os.umask(0o022)
    try:
        repo.backup(destination)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    assert stat.S_IMODE(destination.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(destination.parent.parent.stat().st_mode) == 0o700
    before = destination.read_bytes()
    for path in (destination, tmp_path / 'link'):
        if path != destination:
            path.symlink_to(destination)
        with pytest.raises(ValueError, match='already exists'):
            repo.backup(path)
    assert destination.read_bytes() == before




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
    with Repository(path):pass
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA journal_mode=DELETE')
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
