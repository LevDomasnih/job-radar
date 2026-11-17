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
MODES = {'remote':'Remote', 'hybrid':'Hybrid', 'onsite':'Office'}


def country(value):
    value = str(value).strip()
    if value.upper() in COUNTRIES: return value.upper()
    for code, name in COUNTRIES.items():
        if name.casefold() == value.casefold(): return code
    raise ValueError('Choose a country by name or its two-letter code.')


class Place(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['country','city']
    value: str = Field(min_length=1,max_length=100)
    country: str = ''

    @model_validator(mode='after')
    def valid(self):
        if self.value != self.value.strip() or any(ord(c)<32 or c in ',;·<>' for c in self.value):
            raise ValueError('Choose a city or country; separate places with semicolons.')
        if self.kind=='country': self.value=country(self.value)
        if self.country: self.country=country(self.country)
        return self

    def label(self):
        if self.kind=='country':return COUNTRIES[self.value]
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
    """One persisted destination policy; arrangements are derived source queries."""
    model_config = ConfigDict(extra='forbid')
    base_city: str = Field(default='', max_length=100)
    remote_excluded_countries: list[str] = Field(default_factory=list, max_length=50)
    destinations: list[Destination] = Field(min_length=1, max_length=101)

    @field_validator('base_city')
    @classmethod
    def city(cls, value):
        return Place(kind='city', value=value).value if value else ''

    @field_validator('remote_excluded_countries')
    @classmethod
    def exclusions(cls, values):
        result = [country(value) for value in values]
        if len(set(result)) != len(result):
            raise ValueError('Remove repeated excluded countries.')
        return sorted(result)

    @model_validator(mode='after')
    def distinct(self):
        keys = [(destination.country, destination.city.casefold()) for destination in self.destinations]
        if len(set(keys)) != len(keys):
            raise ValueError('Use one destination per country/city; select all accepted work modes there.')
        for mode in ('hybrid', 'onsite'):
            if sum(mode in destination.modes for destination in self.destinations) > 50:
                raise ValueError('Choose up to 50 physical places for each work mode.')
        return self

    def arrangement(self, mode):
        destinations = [destination for destination in self.destinations if mode in destination.modes]
        return Arrangement(enabled=bool(destinations), anywhere=mode == 'remote',
                           places=[] if mode == 'remote' else [destination.place() for destination in destinations])

    @property
    def remote(self):
        return self.arrangement('remote')

    @property
    def hybrid(self):
        return self.arrangement('hybrid')

    @property
    def onsite(self):
        return self.arrangement('onsite')

    def groups(self):
        groups = {}
        for mode in MODES:
            choice = self.arrangement(mode)
            if not choice.enabled:
                continue
            key = (choice.anywhere, tuple(sorted((place.kind, place.value, place.country) for place in choice.places)))
            groups.setdefault(key, {'modes': [], 'choice': choice})['modes'].append(mode)
        return list(groups.values())
