import json

import httpx
import pytest
from fastapi.testclient import TestClient

from job_radar.platform.models import Assessment, Finding, Settings
from job_radar.platform.security import Vault
from job_radar.platform.inbox import inbox
from job_radar.platform.results import save_evaluation
from job_radar.platform.store import Store
from job_radar.web.app import create_app
from test_dashboard import platform, run_job, sign_in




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
