"""Shared attendance preferences; source geography is a union, never eligibility."""
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Public-domain IANA tzdb iso3166.tab (2025-07-01); bundled for offline names.
COUNTRIES = json.loads(Path(__file__).with_name('countries.json').read_text())
COUNTRIES.update(GB='United Kingdom', US='United States', KR='South Korea', KP='North Korea')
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


class WorkLocations(BaseModel):
    model_config = ConfigDict(extra='forbid')
    remote: Arrangement = Field(default_factory=Arrangement)
    hybrid: Arrangement = Field(default_factory=Arrangement)
    onsite: Arrangement = Field(default_factory=Arrangement)
    shared_in_person: bool = True

    @model_validator(mode='after')
    def valid(self):
        if not any(getattr(self,k).enabled for k in MODES):raise ValueError('Enable at least one working arrangement.')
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
