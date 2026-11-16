"""Bounded collection preferences, shared geography rules and form parsing."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

REGIONS = ('global', 'north_america', 'latam', 'eu', 'uk', 'mena', 'africa', 'apac', 'cis')
WORK_MODES = ('remote', 'hybrid', 'onsite')
EMPLOYMENT = {'full_time': 'Full-time', 'part_time': 'Part-time', 'contract': 'Contract', 'internship': 'Internship'}
LANGUAGES = {'en': 'English', 'de': 'German', 'fr': 'French', 'nl': 'Dutch', 'es': 'Spanish', 'it': 'Italian',
    'pt': 'Portuguese', 'pl': 'Polish', 'sv': 'Swedish', 'da': 'Danish', 'fi': 'Finnish', 'nb': 'Norwegian',
    'cs': 'Czech', 'ro': 'Romanian', 'hu': 'Hungarian', 'el': 'Greek', 'tr': 'Turkish', 'uk': 'Ukrainian',
    'ru': 'Russian', 'ar': 'Arabic', 'he': 'Hebrew', 'ja': 'Japanese', 'ko': 'Korean', 'zh': 'Chinese'}


def tokens(values, *, country=False):
    result = [str(v).strip().upper() if country else str(v).strip() for v in values]
    if any(not v or ',' in v or any(ord(c) < 32 for c in v) for v in result):
        raise ValueError('Use nonempty values without commas or control characters.')
    if len({v.casefold() for v in result}) != len(result):
        raise ValueError('Remove repeated values.')
    return result


class LocationRule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    area: Literal['countries', 'cities', 'region', 'anywhere'] = 'countries'
    countries: list[str] = Field(default_factory=list, max_length=10)
    cities: list[str] = Field(default_factory=list, max_length=10)
    region: Literal['global', 'north_america', 'latam', 'eu', 'uk', 'mena', 'africa', 'apac', 'cis'] = 'eu'
    work_mode: list[Literal['remote', 'hybrid', 'onsite']] = Field(default_factory=list, max_length=3)

    @field_validator('countries')
    @classmethod
    def country_codes(cls, values):
        values = tokens(values, country=True)
        if any(not re.fullmatch(r'[A-Z]{2}', v) for v in values):
            raise ValueError('Use two-letter country codes, such as DE or NL.')
        return values

    @field_validator('cities')
    @classmethod
    def city_names(cls, values):
        values = tokens(values)
        if any(len(v) > 100 for v in values):
            raise ValueError('Keep city names below 101 characters.')
        return values

    @model_validator(mode='after')
    def valid(self):
        if self.area == 'countries' and not self.countries:
            raise ValueError('Choose at least one country for this location rule.')
        if self.area == 'cities' and not self.cities:
            raise ValueError('Enter at least one city for this location rule.')
        if len(set(self.work_mode)) != len(self.work_mode):
            raise ValueError('Remove repeated work modes.')
        return self

    def signature(self):
        where = sorted(self.countries) if self.area == 'countries' else sorted(c.casefold() for c in self.cities) if self.area == 'cities' else self.region if self.area == 'region' else ''
        return self.area, str(where), tuple(sorted(self.work_mode))

    def label(self):
        return ', '.join(self.countries) if self.area == 'countries' else ', '.join(self.cities) if self.area == 'cities' else self.region.replace('_', ' ').title() if self.area == 'region' else 'Anywhere'


class SearchPreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    locations: list[LocationRule] = Field(min_length=1, max_length=5)
    employment_types: list[Literal['full_time', 'part_time', 'contract', 'internship', 'fellowship']] = Field(default_factory=list, max_length=5)
    posting_languages: list[str] = Field(default_factory=list, max_length=20)
    working_languages: str = Field(default='', max_length=1000)
    # None preserves existing snapshots; [] explicitly means no language filter.
    languages: list[str] | None = Field(default=None, max_length=20)
    relocation: Literal['unspecified', 'no', 'possible'] = 'unspecified'
    visa_sponsorship: Literal['unspecified', 'required', 'not_required'] = 'unspecified'
    breadth: Literal['focused', 'balanced', 'exploratory'] = 'balanced'

    @field_validator('posting_languages')
    @classmethod
    def language_codes(cls, values):
        values = tokens(values)
        if any(not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z]{2,8})?', v) for v in values):
            raise ValueError('Choose valid posting language codes.')
        return values

    @field_validator('languages')
    @classmethod
    def selected_languages(cls, values):
        if values is None:return None
        values = cls.language_codes(values)
        if not set(values) <= LANGUAGES.keys():
            raise ValueError('Choose languages from the list.')
        return sorted(values)

    @model_validator(mode='after')
    def distinct(self):
        if len({r.signature() for r in self.locations}) != len(self.locations):
            raise ValueError('Remove duplicate location rules.')
        if len(set(self.employment_types)) != len(self.employment_types):
            raise ValueError('Remove repeated employment types.')
        return self


def effective(settings):
    # No circular inference from existing queries: absent preferences mean the
    # explicitly displayed home-country / any-attendance default only.
    return settings.search_preferences or SearchPreferences(locations=[LocationRule(countries=[settings.country])])


def shared_languages(settings):
    return settings.search_preferences is not None and settings.search_preferences.languages is not None


def posting_languages(prefs):
    return prefs.posting_languages if prefs.languages is None else prefs.languages


def generator_preferences(settings):
    values = effective(settings).model_dump()
    languages = values.pop('languages')
    if languages is not None:
        values.update(posting_languages=languages, working_languages=[LANGUAGES[v] for v in languages], language_policy_version=1)
    return values


def filtering_context(settings):
    if settings.search_preferences is None and settings.location_setup is None:
        return {}
    prefs = effective(settings)
    language_context = ({'working_languages':[LANGUAGES[v] for v in prefs.languages], 'language_policy_version':1}
        if prefs.languages is not None else {'working_languages':prefs.working_languages})
    if settings.location_setup and settings.location_setup.destinations is not None:
        setup=settings.location_setup
        if setup.simple_destinations:
            location={'location_policy_version':2,'base_country':settings.country,'base_city':setup.base_city,
                'destinations':sorted([d.model_dump(exclude={'relocation'}) for d in setup.destinations],key=lambda d:(d['country'],d['city'].casefold()))}
            if setup.remote.enabled and setup.remote_excluded_countries:location['remote_excluded_countries']=sorted(setup.remote_excluded_countries)
            return location | {'employment_types':prefs.employment_types} | language_context
        location={'base_country':settings.country,'base_city':setup.base_city,
            'destinations':sorted([d.model_dump() for d in setup.destinations],key=lambda d:(d['country'],d['city'].casefold())),
            'sponsorship_by_country':{code:setup.sponsorship.get(code,'unspecified') for code in sorted({d.country for d in setup.destinations})}}
        if setup.remote.enabled and setup.remote_excluded_countries:location['remote_excluded_countries']=sorted(setup.remote_excluded_countries)
        return location | {'employment_types':prefs.employment_types} | language_context
    location = ({'arrangements': settings.location_setup.semantics(), 'base_country':settings.country}
        if settings.location_setup else {'locations': [r.model_dump() for r in prefs.locations]})
    if settings.location_setup:
        if settings.location_setup.base_city:location['base_city']=settings.location_setup.base_city
        if settings.location_setup.remote.enabled and settings.location_setup.remote_excluded_countries:
            location['remote_excluded_countries']=sorted(settings.location_setup.remote_excluded_countries)
    return location | {'employment_types': prefs.employment_types,
        'relocation': prefs.relocation, 'visa_sponsorship': prefs.visa_sponsorship} | language_context


def split_values(value):
    return [v.strip() for v in str(value).split(',') if v.strip()]


def location_draft(data):
    text = str(data.get('locations_count', ''))
    if len(text) != 1 or text not in '12345':
        raise ValueError('Keep between one and five location rules.')
    return [{'area': str(data.get(f'loc_{i}_area', 'countries')), 'countries': split_values(data.get(f'loc_{i}_countries', '')),
        'cities': split_values(data.get(f'loc_{i}_cities', '')), 'region': str(data.get(f'loc_{i}_region', 'eu')),
        'work_mode': data.getlist(f'loc_{i}_work_mode')} for i in range(int(text))]


def merge(settings, data, section):
    if section == 'location' and data.get('location_editor_version') == '4':
        return settings.search_preferences
    if section == 'location' and not any(k in data for k in ('locations_count', 'relocation', 'visa_sponsorship')):
        return settings.search_preferences
    values = effective(settings).model_dump()
    if section == 'location':
        if 'locations_count' in data:
            values['locations'] = location_draft(data)
        for key in ('relocation', 'visa_sponsorship'):
            if key in data:
                values[key] = str(data[key])
    elif section == 'search':
        if values['languages'] is not None and data.get('language_selector_present') != '1':
            raise ValueError('Language preferences changed. Reload this page before saving.')
        if data.get('search_options_present') == '1':
            if not set(data.getlist('employment_types')) <= EMPLOYMENT.keys():
                raise ValueError('Choose available employment types.')
            values['employment_types']=data.getlist('employment_types')
            if data.get('language_selector_present') != '1':values['posting_languages']=data.getlist('posting_languages')
        if data.get('language_selector_present') == '1':
            values['languages'] = data.getlist('languages')
        for key in ('working_languages', 'breadth'):
            if key in data:
                values[key] = str(data[key]).strip()
    return SearchPreferences.model_validate(values)


def form_draft(settings, data, section):
    values = effective(settings).model_dump()
    if section == 'location':
        if 'locations_count' in data:
            try:
                values['locations'] = location_draft(data)
            except ValueError:
                pass
        for key in ('relocation', 'visa_sponsorship'):
            if key in data:values[key] = str(data[key])
    if section == 'search':
        if data.get('search_options_present') == '1':
            values.update(employment_types=data.getlist('employment_types'), posting_languages=data.getlist('posting_languages'))
        for key in ('working_languages', 'breadth'):
            if key in data:values[key] = str(data[key])
        if data.get('language_selector_present') == '1':values['languages'] = data.getlist('languages')
    values['selected_languages'] = values['posting_languages'] if values['languages'] is None else values['languages']
    return values
