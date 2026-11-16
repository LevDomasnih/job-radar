"""Shared attendance preferences; source geography is a union, never eligibility."""
import json
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Public-domain IANA tzdb iso3166.tab (2025-07-01); bundled for offline names.
COUNTRIES = json.loads(Path(__file__).with_name('countries.json').read_text())
COUNTRIES.update(GB='United Kingdom', US='United States', KR='South Korea', KP='North Korea')
COUNTRIES=dict(sorted(COUNTRIES.items(),key=lambda item:''.join(c for c in unicodedata.normalize('NFKD',item[1]) if not unicodedata.combining(c)).casefold()))
REGIONS = {'global':'Worldwide remote', 'north_america':'North America', 'latam':'Latin America',
    'eu':'Europe', 'uk':'UK region', 'mena':'Middle East and North Africa', 'africa':'Africa',
    'apac':'Asia Pacific', 'cis':'CIS'}
MODES = {'remote':'Remote', 'hybrid':'Hybrid', 'onsite':'Office'}


def country(value):
    value = str(value).strip()
    if value.upper() in COUNTRIES: return value.upper()
    for code, name in COUNTRIES.items():
        if name.casefold() == value.casefold(): return code
    raise ValueError('Choose a country by name or its two-letter code.')


class Place(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['country','city','region']
    value: str = Field(min_length=1,max_length=100)
    country: str = ''

    @model_validator(mode='after')
    def valid(self):
        if self.value != self.value.strip() or any(ord(c)<32 or c in ',;·<>' for c in self.value):
            raise ValueError('Choose a city or country; separate places with semicolons.')
        if self.kind=='country': self.value=country(self.value)
        if self.kind=='region' and self.value not in REGIONS: raise ValueError('Choose a supported region.')
        if self.country: self.country=country(self.country)
        return self

    def label(self):
        if self.kind=='country':return COUNTRIES[self.value]
        if self.kind=='region':return REGIONS[self.value]
        return self.value+(' · '+COUNTRIES[self.country] if self.country else '')


class Arrangement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    anywhere: bool = False
    places: list[Place] = Field(default_factory=list,max_length=50)

    @model_validator(mode='after')
    def valid(self):
        if self.enabled and not self.anywhere and not self.places:raise ValueError('Choose locations for each enabled working arrangement.')
        if self.anywhere and self.places:raise ValueError('Use Worldwide or selected places, not both.')
        keys=[(p.kind,p.value.casefold(),p.country) for p in self.places]
        if len(set(keys))!=len(keys):raise ValueError('Remove repeated places.')
        return self

    def text(self):
        return 'Worldwide' if self.anywhere else '; '.join(p.label() for p in self.places)


class Destination(BaseModel):
    model_config = ConfigDict(extra='forbid')
    country: str
    city: str = Field(default='',max_length=100)
    modes: list[Literal['remote','hybrid','onsite']] = Field(min_length=1,max_length=3)
    relocation: Literal['unspecified','no','possible'] = 'unspecified'

    @field_validator('country')
    @classmethod
    def code(cls,value):return country(value)

    @field_validator('city')
    @classmethod
    def city_name(cls,value):return Place(kind='city',value=value).value if value else ''

    @field_validator('modes')
    @classmethod
    def unique_modes(cls,values):
        if len(set(values))!=len(values):raise ValueError('Choose each work mode once.')
        return sorted(values)

    def place(self):
        return Place(kind='city',value=self.city,country=self.country) if self.city else Place(kind='country',value=self.country)


class WorkLocations(BaseModel):
    model_config = ConfigDict(extra='forbid')
    base_city: str = Field(default='',max_length=100)
    remote_excluded_countries: list[str] = Field(default_factory=list,max_length=50)
    remote: Arrangement = Field(default_factory=Arrangement)
    hybrid: Arrangement = Field(default_factory=Arrangement)
    onsite: Arrangement = Field(default_factory=Arrangement)
    shared_in_person: bool = True
    destinations: list[Destination] | None = Field(default=None,min_length=1,max_length=101)
    sponsorship: dict[str,Literal['unspecified','required','not_required']] = Field(default_factory=dict,max_length=101)
    # Explicit editor-v4 adoption; old snapshots retain their previous meaning.
    simple_destinations: bool = False

    @field_validator('sponsorship')
    @classmethod
    def country_sponsorship(cls,values):
        result={}
        for name,value in values.items():
            code=country(name)
            if code in result:raise ValueError('Choose sponsorship once per country.')
            result[code]=value
        return result

    @field_validator('base_city')
    @classmethod
    def city(cls,value):
        return Place(kind='city',value=value).value if value else ''

    @field_validator('remote_excluded_countries')
    @classmethod
    def exclusions(cls,values):
        result=[country(value) for value in values]
        if len(set(result))!=len(result):raise ValueError('Remove repeated excluded countries.')
        return sorted(result)

    @model_validator(mode='after')
    def valid(self):
        if self.simple_destinations and self.destinations is None:raise ValueError('Choose destinations for the simplified location setup.')
        if self.destinations is not None:
            keys=[(d.country,d.city.casefold()) for d in self.destinations]
            if len(set(keys))!=len(keys):raise ValueError('Use one destination per country/city; select all accepted work modes there.')
            self.remote=Arrangement(enabled=any('remote' in d.modes for d in self.destinations),anywhere=True)
            for mode in ('hybrid','onsite'):
                places=[d.place() for d in self.destinations if mode in d.modes]
                setattr(self,mode,Arrangement(enabled=bool(places),places=places))
            self.shared_in_person=self.hybrid.places==self.onsite.places
        if not any(getattr(self,k).enabled for k in MODES):raise ValueError('Choose remote work or at least one office place.')
        if self.shared_in_person and self.hybrid.enabled and self.onsite.enabled:
            if (self.hybrid.anywhere,self.hybrid.places)!=(self.onsite.anywhere,self.onsite.places):
                raise ValueError('Shared hybrid and office locations must match.')
        return self

    def groups(self):
        groups={}
        for mode in MODES:
            choice=getattr(self,mode)
            if not choice.enabled:continue
            key=(choice.anywhere,tuple(sorted((p.kind,p.value,p.country) for p in choice.places)))
            if key not in groups:groups[key]={'modes':[], 'choice':choice}
            groups[key]['modes'].append(mode)
        return list(groups.values())

    def semantics(self):
        return {mode:({'enabled':True,'anywhere':getattr(self,mode).anywhere,
            'places':sorted([p.model_dump() for p in getattr(self,mode).places],key=lambda p:(p['kind'],p['value'],p['country']))}
            if getattr(self,mode).enabled else {'enabled':False}) for mode in MODES}


def parse_places(value):
    if len(value)>10000:raise ValueError('Keep location lists below 10,001 characters.')
    chunks=[v.strip() for v in value.split(';') if v.strip()]
    if any(v.casefold()=='worldwide' for v in chunks):
        if len(chunks)!=1:raise ValueError('Use Worldwide or selected places, not both.')
        return {'anywhere':True,'places':[]}
    places=[]
    for chunk in chunks:
        try:places.append(Place(kind='country',value=country(chunk)));continue
        except ValueError:pass
        if len(chunk)==2 and chunk.isascii() and chunk.isupper():
            raise ValueError('Choose a supported country or use the full city name.')
        region=next((k for k,v in REGIONS.items() if v.casefold()==chunk.casefold()),None)
        if region:places.append(Place(kind='region',value=region));continue
        city,sep,base=chunk.partition('·')
        places.append(Place(kind='city',value=city.strip(),country=country(base) if sep else ''))
    return {'anywhere':False,'places':places}


def from_form(data):
    if data.get('location_editor_version') in {'3','4'}:
        from .destination_locations import from_form as destinations_from_form
        return destinations_from_form(data)
    if data.get('location_editor_version')=='2':return from_editor(data)
    values={'shared_in_person':data.get('shared_in_person')=='on'}
    for mode in MODES:
        enabled=data.get(mode+'_enabled')=='on'
        raw=str(data.get(mode+'_places','')).strip()
        if mode=='onsite' and enabled and values['shared_in_person'] and data.get('hybrid_enabled')=='on':
            raw=str(data.get('hybrid_places','')).strip()
        try:places=parse_places(raw)
        except ValueError:
            if enabled:raise
            places={'anywhere':False,'places':[]}
        values[mode]=Arrangement(enabled=enabled,**places)
    return WorkLocations.model_validate(values)


def effective(settings, rules=None):
    if settings.location_setup:return settings.location_setup
    from .search_preferences import effective as preferences
    rules=rules if rules is not None else preferences(settings).locations
    values={}
    for mode in MODES:
        applicable=[r for r in rules if not r.work_mode or mode in r.work_mode]
        anywhere=any(r.area=='anywhere' for r in applicable)
        places=[]
        for rule in applicable:
            additions=([Place(kind='country',value=v) for v in rule.countries] if rule.area=='countries' else
                [Place(kind='city',value=v) for v in rule.cities] if rule.area=='cities' else
                [Place(kind='region',value=rule.region)] if rule.area=='region' else [])
            for place in additions:
                if place not in places:places.append(place)
        values[mode]=Arrangement(enabled=bool(applicable),anywhere=anywhere,places=[] if anywhere else places)
    values['shared_in_person']=(values['hybrid'].anywhere,values['hybrid'].places)==(values['onsite'].anywhere,values['onsite'].places)
    return WorkLocations.model_validate(values)


def draft(settings, data=None, rules=None):
    data=data or {}
    try:
        setup=effective(settings,rules)
        result={'shared_in_person':setup.shared_in_person}
        for mode in MODES:
            result[mode+'_enabled']=getattr(setup,mode).enabled
            result[mode+'_places']=getattr(setup,mode).text()
        if not result['remote_places']:result['remote_places']='Worldwide'
    except ValueError:
        # Keep unsupported legacy codes visible for repair without a GET write
        # or inventing a broader valid policy. Saving still validates strictly.
        from .search_preferences import effective as preferences
        result={'shared_in_person':False}
        for mode in MODES:
            applicable=[r for r in (rules or preferences(settings).locations) if not r.work_mode or mode in r.work_mode]
            result[mode+'_enabled']=bool(applicable)
            result[mode+'_places']='; '.join(r.label() for r in applicable)
    if data.get('location_setup_present')=='1':
        result['shared_in_person']=data.get('shared_in_person')=='on'
        for mode in MODES:
            result[mode+'_enabled']=data.get(mode+'_enabled')=='on'
            result[mode+'_places']=str(data.get(mode+'_places',''))
    return result


def office_rows(data):
    raw=str(data.get('office_count',''))
    if not raw.isascii() or not raw.isdecimal() or len(raw)>3 or not 0<=int(raw)<=100:
        raise ValueError('Keep up to 100 office places, with up to 50 for each arrangement.')
    return [{'place':str(data.get(f'office_{i}_place','')),
        'hybrid':data.get(f'office_{i}_hybrid')=='on',
        'onsite':data.get(f'office_{i}_onsite')=='on'} for i in range(int(raw))]


def from_editor(data):
    base=country(data.get('country',''))
    city=str(data.get('base_city','')).strip()
    if city:
        parsed=parse_places(city)
        if parsed['anywhere'] or len(parsed['places'])!=1 or parsed['places'][0].kind!='city':
            raise ValueError('Enter your base city, or leave it blank.')
        place=parsed['places'][0]
        if place.country and place.country!=base:raise ValueError('Your base city must be in the selected country.')
        city=place.value
    exclusions=str(data.get('remote_excluded_countries','')).strip()
    if len(exclusions)>6000:raise ValueError('Keep up to 50 excluded countries.')
    excluded=[country(v) for v in exclusions.split(';') if v.strip()]
    places={'hybrid':[],'onsite':[]};worldwide={'hybrid':False,'onsite':False};seen=set()
    for row in office_rows(data):
        if not row['place'].strip():continue
        parsed=parse_places(row['place'])
        if not parsed['anywhere'] and len(parsed['places'])!=1:raise ValueError('Use one city or country per office row.')
        key='Worldwide' if parsed['anywhere'] else (parsed['places'][0].kind,parsed['places'][0].value.casefold(),parsed['places'][0].country)
        if key in seen:raise ValueError('Use one row per place; select Hybrid, Office or both.')
        seen.add(key)
        if not row['hybrid'] and not row['onsite']:raise ValueError('Choose Hybrid, Office or both for each place.')
        for mode in places:
            if row[mode]:
                worldwide[mode] |= parsed['anywhere']
                places[mode].extend(parsed['places'])
    return WorkLocations(base_city=city,remote_excluded_countries=excluded,
        remote=Arrangement(enabled=data.get('remote_enabled')=='on',anywhere=True),
        hybrid=Arrangement(enabled=bool(places['hybrid'] or worldwide['hybrid']),anywhere=worldwide['hybrid'],places=places['hybrid']),
        onsite=Arrangement(enabled=bool(places['onsite'] or worldwide['onsite']),anywhere=worldwide['onsite'],places=places['onsite']),
        shared_in_person=(worldwide['hybrid'],places['hybrid'])==(worldwide['onsite'],places['onsite']))


def editor_draft(settings,data=None,rules=None):
    """Render old policy losslessly; adopt worldwide remote only on explicit save."""
    data=data or {}
    old=draft(settings,rules=rules)
    rows={}
    for mode in ('hybrid','onsite'):
        if not old[mode+'_enabled']:continue
        for label in old[mode+'_places'].split(';'):
            if label.strip():rows.setdefault(label.strip(),{'place':label.strip(),'hybrid':False,'onsite':False})[mode]=True
    result={'base_city':settings.location_setup.base_city if settings.location_setup else '',
        'remote_enabled':old['remote_enabled'],
        'remote_excluded_countries':'; '.join(COUNTRIES[c] for c in settings.location_setup.remote_excluded_countries) if settings.location_setup else '',
        'offices':list(rows.values()),'legacy_remote_scope':old['remote_enabled'] and old['remote_places']!='Worldwide'}
    if data.get('location_editor_version')=='2':
        for key in ('base_city','remote_excluded_countries'):result[key]=str(data.get(key,''))
        result['remote_enabled']=data.get('remote_enabled')=='on'
        try:result['offices']=office_rows(data)
        except ValueError:pass
    if not result['offices']:result['offices']=[{'place':'','hybrid':True,'onsite':True}]
    return result
