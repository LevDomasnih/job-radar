"""Bounded owner-only search-plan snapshots, independent of evaluation caches."""
import json
import uuid

from job_radar.platform.discovery import DiscoverySearch
from job_radar.platform.models import Settings, fingerprint
from job_radar.storage.repository import now

MAX_PRESETS = 50


def plan_version(settings):
    return fingerprint([s.model_dump() for s in settings.searches])


def starter_version(selected):
    from .discovery import STARTERS
    return fingerprint([(key, STARTERS[key]) for key in selected])


def listing(store, user_id):
    return [dict(r) for r in store.db.execute('SELECT id,name,revision,created_at,updated_at FROM search_presets WHERE user_id=? ORDER BY name,id',(user_id,))]


def valid_name(value):
    value=value.strip()
    if not 1<=len(value)<=80 or any(ord(c)<32 for c in value):
        raise ValueError('Use a preset name of 1–80 characters.')
    return value


def insert(store,user_id,name,entries):
    if not entries:raise ValueError('Keep between 1 and 10 searches.')
    name=valid_name(name)
    if store.db.execute('SELECT count(*) FROM search_presets WHERE user_id=?',(user_id,)).fetchone()[0]>=MAX_PRESETS:
        raise ValueError('Keep at most 50 presets.')
    if store.db.execute('SELECT 1 FROM search_presets WHERE user_id=? AND name=?',(user_id,name)).fetchone():
        raise ValueError('A preset already uses this name.')
    entries=Settings(searches=entries).searches
    ident=str(uuid.uuid4())
    store.db.execute('INSERT INTO search_presets VALUES (?,?,?,?,1,?,?)',(ident,user_id,name,json.dumps([e.model_dump() for e in entries]),now(),now()))
    return ident


def mutate(store,user_id,ident,revision,action,*,name='',version=''):
    """Caller owns the write transaction. Stale forms cannot overwrite/delete."""
    row=store.db.execute('SELECT * FROM search_presets WHERE id=? AND user_id=?',(ident,user_id)).fetchone()
    if not row:raise LookupError('Preset not found.')
    if str(row['revision'])!=str(revision):raise ValueError('This preset changed. Reload before continuing.')
    if action=='delete':
        store.db.execute('DELETE FROM search_presets WHERE id=? AND user_id=?',(ident,user_id))
    elif action=='rename':
        name=valid_name(name)
        if store.db.execute('SELECT 1 FROM search_presets WHERE user_id=? AND name=? AND id!=?',(user_id,name,ident)).fetchone():
            raise ValueError('A preset already uses this name.')
        store.db.execute('UPDATE search_presets SET name=?,revision=revision+1,updated_at=? WHERE id=? AND user_id=?',(name,now(),ident,user_id))
    elif action=='duplicate':
        names={r['name'].casefold() for r in listing(store,user_id)}
        for i in range(1,MAX_PRESETS+2):
            name=row['name'][:65]+(' (copy)' if i==1 else f' (copy {i})')
            if name.casefold() not in names:break
        return insert(store,user_id,name,json.loads(row['searches_json']))
    elif action=='apply':
        current=store.settings(user_id)
        if version!=plan_version(current):raise ValueError('Active searches changed. Reload before applying a preset.')
        entries=[DiscoverySearch.model_validate(e) for e in json.loads(row['searches_json'])]
        if not entries:raise ValueError('Keep between 1 and 10 searches.')
        from .discovery import role_searches
        entries=role_searches(entries)
        updated=Settings.model_validate(current.model_dump()|{'searches':[e.model_dump() for e in entries]})
        store.save_settings(user_id,updated)
        store.initialize_search(user_id, source='preset', label=row['name'])
    else:raise ValueError('Choose a valid preset action.')
    return ident


def replace(store,user_id,target,entries):
    if not entries:raise ValueError('Keep between 1 and 10 searches.')
    ident,separator,revision=target.partition(':')
    row=store.db.execute('SELECT revision FROM search_presets WHERE id=? AND user_id=?',(ident,user_id)).fetchone()
    if not row or not separator:raise ValueError('Choose one of your presets.')
    if str(row['revision'])!=revision:raise ValueError('This preset changed. Reload before updating it.')
    checked=Settings(searches=entries).searches
    store.db.execute('UPDATE search_presets SET searches_json=?,revision=revision+1,updated_at=? WHERE id=? AND user_id=?',
        (json.dumps([e.model_dump() for e in checked]),now(),ident,user_id))
