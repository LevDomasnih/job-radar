import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform.models import Assessment, Finding, Settings
from job_radar.platform.security import Vault
from job_radar.platform.service import inbox, save_evaluation
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, run_job, sign_in


@pytest.mark.parametrize("provider", ["direct", "openrouter"])
def test_upgrade_preserves_accounts_secrets_history_and_user_preferences(platform, provider):
    db, key, alice, bob = platform
    vault = Vault(key)
    with Store(db) as store:
        settings = store.settings(alice)
        settings.product_interests = "Developer tools"
        settings.criteria[2].weight = 7
        settings.openrouter_model = "z-ai/glm-5.3-flash"
        legacy = settings.model_dump() | {"screening": "gemini", "ai_provider": provider,
                                         "jev_model": "jev-1.13.0", "gemini_model": "gemini-3.1-flash-lite"}
        old_json = json.dumps(legacy)
        done = store.enqueue(alice, "evaluate")
        with store.db:
            store.db.execute("UPDATE app_runs SET status='complete',settings_json=? WHERE id=?", (old_json, done))
        queued = store.enqueue(alice, "evaluate")
        store.save_secret(alice, "telegram", "mock-telegram", vault)
        if provider == "openrouter":
            store.save_secret(alice, "openrouter", "mock-openrouter", vault)
        # Old-purpose ciphertext remains available for backups/history, but no
        # active adapter or credential route may use or replace it.
        ciphertext = vault.fernet.encrypt(json.dumps([alice, "gemini", "mock-retired-key"]).encode()).decode()
        with store.db:
            store.db.execute("INSERT INTO user_secrets VALUES (?,?,?,?)", (alice, "gemini", ciphertext, "before-upgrade"))
            store.db.execute("UPDATE user_settings SET settings_json=? WHERE user_id=?", (old_json, alice))
            store.db.execute("UPDATE app_runs SET settings_json=? WHERE id=?", (old_json, queued))
            store.db.execute("INSERT INTO user_jobs (user_id,job_id,notes,updated_at) VALUES (?,1,'Private review note','before-upgrade')", (alice,))
        job = dict(store.db.execute("SELECT * FROM jobs").fetchone())
        result = Assessment(provider="gemini", model="historical", findings=[Finding(criterion_id="technical_fit", value=8)])
        save_evaluation(store, alice, job, "old-provider-key", result, settings, done)
        historical = dict(store.db.execute("SELECT * FROM evaluations").fetchone())
        before_secrets = [tuple(r) for r in store.db.execute("SELECT * FROM user_secrets ORDER BY kind")]
        before_users = [tuple(r) for r in store.db.execute("SELECT * FROM users ORDER BY id")]
        # Simulate reopening a database last used by the previous application.
        with store.db:
            store.db.execute("DELETE FROM schema_migrations WHERE version='003_openrouter_only.sql'")
    key_bytes = key.read_bytes()
    for _ in range(2):  # Reopening also verifies idempotent migration application.
        with Store(db) as store:
            current = store.settings(alice)
            assert current.screening == "llm"
            assert current.product_interests == "Developer tools" and current.criteria[2].weight == 7
            assert current.openrouter_model == "z-ai/glm-5.3-flash"
            assert not {"ai_provider", "gemini_model", "jev_model"} & current.model_dump().keys()
            assert Settings.model_validate_json(store.db.execute("SELECT settings_json FROM app_runs WHERE id=?", (queued,)).fetchone()[0]) == current
            assert store.db.execute("SELECT settings_json FROM app_runs WHERE id=?", (done,)).fetchone()[0] == old_json
            assert dict(store.db.execute("SELECT * FROM evaluations").fetchone()) == historical
            assert [tuple(r) for r in store.db.execute("SELECT * FROM user_secrets ORDER BY kind")] == before_secrets
            assert [tuple(r) for r in store.db.execute("SELECT * FROM users ORDER BY id")] == before_users
            assert inbox(store, alice)[0]["notes"] == "Private review note"
            assert inbox(store, alice)[0]["stale"]
            assert inbox(store, bob)[0]["pending"]
    assert key.read_bytes() == key_bytes


@pytest.mark.parametrize("kind", ["jev", "gemini"])
def test_retired_credentials_cannot_be_saved_or_used(platform, kind):
    db, key, alice, _ = platform
    with TestClient(create_app(db, key)) as client:
        csrf = sign_in(client)
        assert client.post(f"/connections/credentials/{kind}", data={"csrf": csrf, "token": "mock-retired-key"}).status_code == 404
        assert client.post(f"/connections/credentials/{kind}", data={"csrf": csrf, "action": "delete"}).status_code == 404
    vault = Vault(key)
    with Store(db) as store:
        with pytest.raises(ValueError):
            store.save_secret(alice, kind, "mock-retired-key", vault)
        ciphertext = vault.fernet.encrypt(json.dumps([alice, kind, "mock-retired-key"]).encode()).decode()
        with store.db:
            store.db.execute("INSERT INTO user_secrets VALUES (?,?,?,?)", (alice, kind, ciphertext, "before-upgrade"))
        settings = store.settings(alice)
        settings.screening = "jev" if kind == "jev" else "llm"
        store.save_settings(alice, settings)
        def forbidden(request):
            raise AssertionError("A retired credential must not authorize any AI request")
        with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
            status, _ = run_job(store, vault, alice, client)
        assert status == "partial" and inbox(store, alice)[0]["pending"]
        assert store.db.execute("SELECT count(*) FROM usage_ledger").fetchone()[0] == 0
