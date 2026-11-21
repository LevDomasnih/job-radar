"""Personal source searches; collection choices never become AI ranking criteria."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from job_radar.config import SearchConfig
from job_radar.platform.security import digest
from job_radar.platform.search_preferences import country_codes, city_names, language_codes

LEVELS = ('intern', 'junior', 'middle', 'senior', 'lead', 'staff', 'principal', 'c_level')
REGIONS = ('global', 'north_america', 'latam', 'eu', 'uk', 'mena', 'africa', 'apac', 'cis', 'none')
SEARCH_REQUIRED = 'Choose a search in Search setup before collecting positions.'
STARTERS = {
    'backend': ('Backend engineering', 'Server-side applications and services.',
                ('backend engineer', 'backend developer', 'Backendentwickler', 'Softwareentwickler Backend')),
    'frontend': ('Frontend engineering', 'Web interfaces and frontend applications.',
                 ('frontend engineer', 'frontend developer', 'front-end developer', 'Frontendentwickler')),
    'platform': ('Platform & reliability', 'Infrastructure, cloud platforms and reliability.',
                 ('platform engineer', 'site reliability engineer', 'DevOps engineer', 'cloud engineer')),
    'data': ('Data & AI', 'Data engineering, analytics and applied machine learning.',
             ('data engineer', 'data analyst', 'data scientist', 'machine learning engineer', 'analytics engineer')),
    'security': ('Security', 'Security engineering, analysis and operations.',
                 ('security engineer', 'security analyst', 'IT security specialist', 'cybersecurity analyst')),
    'design': ('Design & research', 'Product interfaces and user research.',
               ('UX designer', 'UI designer', 'product designer', 'user researcher')),
    'product': ('Product & projects', 'Product ownership and project delivery.',
                ('product manager', 'product owner', 'project manager', 'Projektmanager')),
    'clinical': ('Clinical research', 'Study coordination and clinical research support.',
                 ('study coordinator', 'clinical research coordinator', 'study nurse', 'Studienassistent', 'Studienkoordinator')),
    'operations': ('Business & operations', 'Business, supply-chain and operational analysis.',
                   ('business analyst', 'operations analyst', 'supply chain analyst', 'inventory analyst')),
    'commercial': ('Sales & customer success', 'Sales, account development and customer success.',
                   ('account executive', 'sales engineer', 'customer success manager', 'business development manager')),
}
PRESETS = {key: value[0] for key, value in STARTERS.items()} | {'custom': 'Start from scratch'}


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
    employment_types: list[Literal['full_time','part_time','contract','internship']] = Field(default_factory=list, max_length=4)
    posting_languages: list[str] = Field(default_factory=list, max_length=20)

    @field_validator('countries')
    @classmethod
    def valid_countries(cls, values):
        return country_codes(values)

    @field_validator('cities')
    @classmethod
    def valid_cities(cls, values):
        return city_names(values)

    @field_validator('posting_languages')
    @classmethod
    def valid_languages(cls, values):
        return language_codes(values)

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
    if name not in PRESETS:raise ValueError('Choose an available preset.')
    if name=='custom':return [DiscoverySearch(name='My search',query='engineer',country=country)]
    query = ' OR '.join('"'+term+'"' if ' ' in term else term for term in STARTERS[name][2])
    base=dict(name=PRESETS[name],query=query,country=country,geography='anywhere')
    return [DiscoverySearch(**base)]


def starter_searches(values, country='DE'):
    if not 1 <= len(values) <= 10 or len(set(values)) != len(values) or not set(values) <= STARTERS.keys():
        raise ValueError('Choose between 1 and 10 different starter presets.')
    return [search for key in values for search in preset(key, country)]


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
    entries = [search.model_copy(update={'posting_languages': settings.search_preferences.languages}) for search in entries]
    result=[]
    for role in role_searches(entries):
        for group in settings.location_setup.groups():
            places=group['choice']
            result.append(role.model_copy(update={'geography':'anywhere' if places.anywhere else 'places',
                'country':settings.country,'work_mode':group['modes'],
                'countries':[p.value for p in places.places if p.kind=='country'],
                'cities':city_names([p.value for p in places.places if p.kind=='city'])}))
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
                  cancelled=cancelled,owner_id=user_id,cursor_owner=user_id,app_run_id=run_id,classify_jobs=False)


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
    """Keep discovered positions and all position-specific private work visible."""
    return f'''(EXISTS (SELECT 1 FROM user_discoveries ud WHERE ud.user_id=? AND ud.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM user_jobs uj WHERE uj.user_id=? AND uj.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM evaluations ev WHERE ev.user_id=? AND ev.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM ai_attempts at WHERE at.user_id=? AND at.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM applications ap WHERE ap.user_id=? AND ap.job_id={alias}.id)
        OR EXISTS (SELECT 1 FROM run_results rr JOIN app_runs ar ON ar.id=rr.run_id
                   WHERE ar.user_id=? AND rr.job_id={alias}.id))'''


def in_scope(store, user_id, job_id):
    return bool(store.db.execute('SELECT 1 FROM jobs j WHERE j.id=? AND ' + scope('j'), (job_id,) + (user_id,) * 6).fetchone())
