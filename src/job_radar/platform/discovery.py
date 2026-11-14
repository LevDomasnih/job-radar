"""Personal source searches; collection choices never become AI ranking criteria."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from job_radar.config import SearchConfig
from job_radar.platform.security import digest
from job_radar.storage.repository import now

LEVELS = ('intern', 'junior', 'middle', 'senior', 'lead', 'staff', 'principal', 'c_level')
REGIONS = ('global', 'north_america', 'latam', 'eu', 'uk', 'mena', 'africa', 'apac', 'cis', 'none')
PRESETS = {'backend': 'Backend engineering', 'platform': 'Platform & reliability',
           'frontend': 'Frontend engineering', 'data': 'Data engineering', 'custom': 'Start from scratch'}


class DiscoverySearch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    enabled: bool = True
    query: str = Field(min_length=1, max_length=600)
    fields: Literal['title', 'title,description', 'title,company,description,location'] = 'title'
    geography: Literal['country', 'region', 'anywhere'] = 'country'
    country: str = Field(default='DE', pattern=r'^[A-Z]{2}$')
    region: Literal['global','north_america','latam','eu','uk','mena','africa','apac','cis','none'] = 'eu'
    seniority: list[Literal['intern','junior','middle','senior','lead','staff','principal','c_level']] = Field(default_factory=list, max_length=8)
    include_unspecified: bool = True
    work_mode: list[Literal['remote','hybrid','onsite']] = Field(default_factory=list, max_length=3)
    categories: list[str] = Field(default_factory=list, max_length=15)

    @model_validator(mode='after')
    def valid(self):
        import re
        if not self.name.strip() or not self.query.strip() or any(ord(c)<32 for c in self.query) or len(self.query.split(' OR '))>5:
            raise ValueError('Give each search a name and query with at most five OR alternatives.')
        if any(not re.fullmatch(r'[a-z][a-z0-9_]{0,49}', c) for c in self.categories):
            raise ValueError('Categories must be source facet slugs, separated by commas.')
        for values in (self.seniority,self.work_mode,self.categories):
            if len(set(values))!=len(values):raise ValueError('Remove duplicate filters.')
        return self


def preset(name, country='DE'):
    terms = {'backend': 'backend OR software', 'platform': 'platform OR infrastructure OR sre',
             'frontend': 'frontend OR front-end', 'data': 'data engineer OR analytics engineer'}
    if name not in PRESETS:raise ValueError('Choose an available preset.')
    if name=='custom':return [DiscoverySearch(name='My search',query='engineer',country=country)]
    base=dict(name=PRESETS[name],query=terms[name],country=country,seniority=['senior','staff','lead'])
    return [DiscoverySearch(**base), DiscoverySearch(**(base|{'name':PRESETS[name]+' · Europe remote'}),geography='region',work_mode=['remote'])]


def params(search, config):
    result={'q':search.query,'q_fields':search.fields,'description_format':'html',
            'open_within_days':config.open_within_days,'sort':'created_at','order':'desc'}
    if search.geography=='country':result['countries']=search.country
    elif search.geography=='region':result['regions']=search.region
    if search.seniority:
        result['seniority']=','.join(search.seniority)
        result['seniority_include_unspecified']=str(search.include_unspecified).lower()
    if search.work_mode:result['work_mode']=','.join(search.work_mode)
    if search.categories:result['category']=','.join(search.categories)
    return result


def collect(store, source, settings, user_id, cancelled, *, run_id=None):
    """Use the proven ingestion transaction/protocol, with opaque owner-scoped IDs."""
    from job_radar.config import Profile
    from job_radar.ingestion.pipeline import ingest
    from job_radar.platform.models import fingerprint
    searches=[]
    for search in settings.searches:
        if not search.enabled:continue
        ident='P'+digest(user_id)[:20]+'-'+fingerprint(search.model_dump(exclude={"name","enabled"}))[:20]
        searches.append(PersonalSegment(id=ident,name=search.name,search=search))
    config=PersonalConfig(searches=searches,open_within_days=settings.queue_max_age_days,
                        max_records_per_search=settings.collection_limit)
    return ingest(store,source,config,Profile(),discovery_country=settings.country,
                  cancelled=cancelled,owner_id=user_id,cursor_owner=user_id,app_run_id=run_id)


class PersonalSegment(BaseModel):
    id: str
    name: str
    search: DiscoverySearch
    max_records: int | None = None

    @property
    def geography(self):return self.search.geography

    @property
    def queries(self):return [self.search.query]


class PersonalConfig(SearchConfig):
    searches: list[PersonalSegment]


def scope(alias='j'):
    """Used only for configured personal discovery; legacy CLI accounts retain their pool."""
    return f'''(EXISTS (SELECT 1 FROM user_discoveries ud WHERE ud.user_id=? AND ud.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM user_jobs uj WHERE uj.user_id=? AND uj.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM evaluations ev WHERE ev.user_id=? AND ev.job_id={alias}.id))'''


def retain_legacy_pool(store, user_id):
    if store.settings(user_id).searches is None:
        store.db.execute('INSERT OR IGNORE INTO user_discoveries SELECT ?,id,? FROM jobs',(user_id,now()))
