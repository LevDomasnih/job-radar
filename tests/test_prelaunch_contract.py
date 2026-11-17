"""Current snapshots, failure atomicity and explicit pre-launch schema boundaries."""
import json
import sqlite3
import runpy
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from job_radar.platform import account_deletion, cv, destination_locations, notes, profile
from job_radar.platform.evaluation import context, evaluation_key, key_builder, screening_key
from job_radar.platform.locations import Destination, WorkLocations
from job_radar.platform.models import Settings
from job_radar.platform.security import Vault
from job_radar.platform.store import Store
from test_dashboard import platform


def test_schema_inventory_does_not_depend_on_filesystem_iteration_order(monkeypatch):
    inventory = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/schema_inventory.py'))['inventory']
    expected = inventory()
    original = Path.rglob
    monkeypatch.setattr(Path, 'rglob', lambda path, pattern: iter(reversed(list(original(path, pattern)))))
    assert inventory() == expected


@pytest.mark.parametrize('version',[None,0,2,'1',True])
def test_unsupported_frozen_snapshots_fail_closed(version):
    raw=Settings().model_dump()
    if version is None:raw.pop('snapshot_version')
    else:raw['snapshot_version']=version
    with pytest.raises(ValidationError,match='Unsupported settings snapshot'):
        Settings.model_validate_json(json.dumps(raw))


def test_current_profile_requires_cv_and_target_and_has_no_retired_fields():
    settings=Settings()
    assert not profile.ready(settings)
    settings.target_roles='Platform ownership'
    assert not profile.ready(settings)
    for field in ('current_title','profile_version','matching_policy','education_focus','minimum_coverage'):
        with pytest.raises(ValidationError):Settings.model_validate(settings.model_dump()|{field:'retired'})


def test_paid_keys_depend_on_content_and_ignore_local_weights_and_note_edits(platform):
    db,key,owner,_=platform
    with Store(db) as store:
        settings=store.settings(owner)
        job=dict(store.db.execute('SELECT * FROM jobs').fetchone())
        final,screen=evaluation_key(job,settings),screening_key(job,settings)
        assert key_builder(settings)(job)==final
        assert key_builder(settings,screening=True)(job)==screen
        settings.criteria[2].weight=13
        settings.equity_expected=True
        settings.equity_weight=7
        settings.search_notes='Private generation guidance'
        store.save_settings(owner,settings)
        cv.replace(store,Vault(key),owner,cv.metadata(store,owner)['revision'],'renamed.docx',b'new-private-container',cv.text(settings,Vault(key),owner))
        settings=store.settings(owner)
        assert evaluation_key(job,settings)==final and screening_key(job,settings)==screen
        company=store.db.execute('SELECT id FROM companies').fetchone()[0]
        notes.save(store,owner,company,'NEVER_SEND_COMPANY_NOTE')
        assert 'NEVER_SEND_COMPANY_NOTE' not in json.dumps(context(job,settings,cv_text=cv.text(settings,Vault(key),owner)))
        assert evaluation_key(job,settings)==final
        settings.additional_skills='New Rust experience'
        assert evaluation_key(job,settings)!=final and screening_key(job,settings)!=screen


def test_nested_helpers_never_commit_related_mutations_and_revisions_reject_stale_edits(platform):
    db,_,owner,_=platform
    with Store(db) as store:
        before=store.settings(owner).model_dump_json(); revision=store.settings_revision(owner)
        with pytest.raises(RuntimeError):
            with store.transaction():
                settings=store.settings(owner);settings.background='Must roll back'
                store.save_settings(owner,settings,expected_revision=revision)
                store.save_run_result(owner,store.enqueue(owner,'evaluate'),1,{'private':'rollback'})
                raise RuntimeError('rollback operation')
        assert store.settings(owner).model_dump_json()==before
        assert store.settings_revision(owner)==revision
        assert not store.db.execute('SELECT 1 FROM app_runs').fetchone()
        store.save_settings(owner,store.settings(owner),expected_revision=revision)
        with pytest.raises(ValueError,match='Settings changed'):
            store.save_settings(owner,store.settings(owner),expected_revision=revision)
        assert store.settings_revision(owner)==revision+1


def test_fresh_schema_concurrent_open_reopen_backup_and_integrity(tmp_path):
    path=tmp_path/'fresh.db'
    def open_db(_):
        with Store(path) as store:
            assert store.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            return {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    with ThreadPoolExecutor(max_workers=4) as pool: schemas=list(pool.map(open_db,range(4)))
    assert all(schema==schemas[0] for schema in schemas)
    assert not {'company_evidence','company_products','company_marks','research_excerpts','invitations'}&schemas[0]
    with Store(path) as store:
        owner=store.create_user('fresh@example.test','a-long-private-password')
        backup=tmp_path/'backups'/'snapshot.db'
        store.backup(backup)
    with Store(path) as store:assert store.settings_revision(owner)==1
    with Store(backup) as restored:
        assert restored.db.execute('SELECT id FROM users').fetchone()[0]==owner
        assert not restored.db.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('history',[False,True])
def test_old_database_is_rejected_without_erasing_data(tmp_path,history):
    path=tmp_path/'old.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE retained(private TEXT)');db.execute("INSERT INTO retained VALUES ('keep me')")
        if history:
            db.execute('CREATE TABLE schema_migrations(version TEXT PRIMARY KEY,applied_at TEXT NOT NULL)')
            db.execute("INSERT INTO schema_migrations VALUES ('001_initial.sql','before')")
    with pytest.raises(ValueError,match='Unsupported'):
        Store(path)
    with sqlite3.connect(path) as db:assert db.execute('SELECT private FROM retained').fetchone()[0]=='keep me'


def test_destinations_keep_alternatives_whole_and_bound_physical_places():
    policy=WorkLocations(destinations=[Destination(country='DE',modes=['remote']),Destination(country='GB',city='London',modes=['hybrid'])])
    assert policy.remote.anywhere and policy.destinations[0].country=='DE'
    assert policy.hybrid.places[0].value=='London'
    with pytest.raises(ValidationError):WorkLocations(destinations=policy.destinations*2)
    with pytest.raises(ValidationError):WorkLocations(destinations=[Destination(country='DE',city='Place '+str(i),modes=['onsite']) for i in range(51)])
    with pytest.raises(ValidationError):Destination(country='DE',modes=['remote'],relocation='required')
