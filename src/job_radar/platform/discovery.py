"""Personal source searches; collection choices never become AI ranking criteria."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from job_radar.config import SearchConfig
from job_radar.platform.security import digest
from job_radar.storage.repository import now
from job_radar.platform.search_preferences import LocationRule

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
    geography: Literal['country', 'countries', 'cities', 'region', 'anywhere', 'places'] = 'country'
    country: str = Field(default='DE', pattern=r'^[A-Z]{2}$')
    region: Literal['global','north_america','latam','eu','uk','mena','africa','apac','cis','none'] = 'eu'
    seniority: list[Literal['intern','junior','middle','senior','lead','staff','principal','c_level']] = Field(default_factory=list, max_length=8)
    include_unspecified: bool = True
    work_mode: list[Literal['remote','hybrid','onsite']] = Field(default_factory=list, max_length=3)
    categories: list[str] = Field(default_factory=list, max_length=15)
    countries: list[str] = Field(default_factory=list, max_length=50)
    cities: list[str] = Field(default_factory=list, max_length=50)
    regions: list[str] = Field(default_factory=list, max_length=9)
    employment_types: list[Literal['full_time','part_time','contract','internship','fellowship']] = Field(default_factory=list, max_length=5)
    posting_languages: list[str] = Field(default_factory=list, max_length=20)

    @field_validator('countries')
    @classmethod
    def valid_countries(cls, values):
        return LocationRule.country_codes(values)

    @field_validator('cities')
    @classmethod
    def valid_cities(cls, values):
        return LocationRule.city_names(values)

    @field_validator('posting_languages')
    @classmethod
    def valid_languages(cls, values):
        from job_radar.platform.search_preferences import SearchPreferences
        return SearchPreferences.language_codes(values)

    @model_validator(mode='after')
    def valid(self):
        import re
        if not self.name.strip() or not self.query.strip() or any(ord(c)<32 for c in self.query) or len(self.query.split(' OR '))>5:
            raise ValueError('Give each search a name and query with at most five OR alternatives.')
        if any(not re.fullmatch(r'[a-z][a-z0-9_]{0,49}', c) for c in self.categories):
            raise ValueError('Categories must be source facet slugs, separated by commas.')
        if self.geography=='countries' and not self.countries:raise ValueError('Enter at least one country.')
        if self.geography=='cities' and not self.cities:raise ValueError('Enter at least one city.')
        if not set(self.regions)<=set(REGIONS) or len(set(self.regions))!=len(self.regions):raise ValueError('Choose valid, distinct regions.')
        if self.geography=='places' and not (self.countries or self.cities or self.regions):raise ValueError('Choose locations for this search.')
        for values in (self.seniority,self.work_mode,self.categories,self.employment_types):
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
    elif search.geography=='countries':result['countries']=','.join(search.countries)
    elif search.geography=='cities':result['cities']=','.join(search.cities)
    elif search.geography=='region':result['regions']=search.region
    elif search.geography=='places':
        if search.countries:result['countries']=','.join(search.countries)
        if search.cities:result['cities']=','.join(search.cities)
        if search.regions:result['regions']=','.join(search.regions)
    if search.seniority:
        result['seniority']=','.join(search.seniority)
        result['seniority_include_unspecified']=str(search.include_unspecified).lower()
    if search.work_mode:result['work_mode']=','.join(search.work_mode)
    if search.categories:result['category']=','.join(search.categories)
    if search.employment_types:result['employment_type']=','.join(search.employment_types)
    if search.posting_languages:result['posting_language']=','.join(search.posting_languages)
    return result


def identity(search):
    """New empty fields must not rename existing personal source segments."""
    value=search.model_dump(exclude={'name','enabled'})
    for key in ('countries','cities','regions','employment_types','posting_languages'):
        if not value[key]:value.pop(key)
    return value


def legacy_plan(country):
    """Capture the dashboard's legacy role queries before adopting shared places."""
    from job_radar.config import load_searches
    result=[]
    try:legacy=load_searches('config/searches.yaml')
    except (OSError,ValueError):
        raise ValueError('Save your role queries in Search setup before configuring shared locations.') from None
    for item in legacy.searches:
        for query in item.queries:
            result.append(DiscoverySearch(name=item.name,query=query,country=country,
                seniority=[item.seniority],categories=item.category,
                geography='country' if item.geography=='germany' else 'region',
                region='eu',work_mode=[] if item.geography=='germany' else ['remote']))
    if len(result)>10:raise ValueError('Save up to ten role queries in Search setup before adopting shared locations.')
    return result


def role_searches(searches):
    """Strip only geography/attendance; deduplicate old expanded role copies."""
    from .models import fingerprint
    result=[]; seen={}
    for search in searches:
        role=search.model_copy(update={'geography':'anywhere','countries':[],'cities':[],'regions':[],
            'region':'eu','country':'DE','work_mode':[]})
        key=fingerprint(identity(role))
        if key not in seen:seen[key]=len(result);result.append(role)
        else:result[seen[key]].enabled=result[seen[key]].enabled or role.enabled
    return result


def effective_searches(settings, searches=None):
    entries=searches if searches is not None else settings.searches
    if entries is None:return []
    from .search_preferences import shared_languages
    if shared_languages(settings):
        entries=[s.model_copy(update={'posting_languages':settings.search_preferences.languages}) for s in entries]
    if settings.location_setup is None:return entries
    result=[]
    for role in role_searches(entries):
        for group in settings.location_setup.groups():
            places=group['choice']
            result.append(role.model_copy(update={'geography':'anywhere' if places.anywhere else 'places',
                'country':settings.country,'work_mode':[] if len(group['modes'])==3 else group['modes'],
                'countries':[p.value for p in places.places if p.kind=='country'],
                'cities':list(dict.fromkeys(p.value for p in places.places if p.kind=='city')),
                'regions':[p.value for p in places.places if p.kind=='region']}))
    if len(result)>30:raise ValueError('Keep up to ten role queries and three working arrangements.')
    return result


def collect(store, source, settings, user_id, cancelled, *, run_id=None):
    """Use the proven ingestion transaction/protocol, with opaque owner-scoped IDs."""
    from job_radar.config import Profile
    from job_radar.ingestion.pipeline import ingest
    from job_radar.platform.models import fingerprint
    searches=[]
    for search in effective_searches(settings):
        if not search.enabled:continue
        ident='P'+digest(user_id)[:20]+'-'+fingerprint(identity(search))[:20]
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
