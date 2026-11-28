"""Bounded collection preferences, shared geography rules and form parsing."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

WORK_MODES = ('remote', 'hybrid', 'onsite')
EMPLOYMENT = {'full_time': 'Full-time', 'part_time': 'Part-time', 'contract': 'Contract', 'internship': 'Internship'}
CONTRACT_DURATIONS = {
    'any': 'All roles (default)',
    'unlimited': 'Unlimited duration (permanent)',
    'limited': 'Limited duration (fixed-term / contract)',
}
CONTRACT_DURATION_LABELS = {
    'any': 'All durations',
    'unlimited': 'Unlimited duration',
    'limited': 'Limited duration',
}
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


def country_codes(values):
    from .locations import country
    return [country(value) for value in tokens(values, country=True)]


def city_names(values):
    from .locations import Place
    return [Place(kind='city', value=value).value for value in tokens(values)]


class SearchPreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    employment_types: list[Literal['full_time', 'part_time', 'contract', 'internship']] = Field(default_factory=list, max_length=4)
    contract_duration: Literal['any', 'unlimited', 'limited'] = 'any'
    languages: list[str] = Field(default_factory=list, max_length=20)
    breadth: Literal['focused', 'balanced', 'exploratory'] = 'balanced'

    @field_validator('languages')
    @classmethod
    def selected_languages(cls, values):
        values = language_codes(values)
        if not set(values) <= LANGUAGES.keys():
            raise ValueError('Choose languages from the list.')
        return sorted(values)

    @field_validator('employment_types')
    @classmethod
    def distinct_employment(cls, values):
        if len(set(values)) != len(values):
            raise ValueError('Remove repeated employment types.')
        return values


def language_codes(values):
    values = tokens(values)
    if any(not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z]{2,8})?', value) for value in values):
        raise ValueError('Choose valid posting language codes.')
    return values


def generator_preferences(settings):
    return {'employment_types': settings.search_preferences.employment_types,
            'posting_languages': settings.search_preferences.languages,
            'working_languages': [LANGUAGES[value] for value in settings.search_preferences.languages],
            'breadth': settings.search_preferences.breadth}


def filtering_context(settings):
    setup = settings.location_setup
    context = {'base_country': settings.country, 'base_city': setup.base_city,
               'destinations': sorted([destination.model_dump() for destination in setup.destinations],
                                      key=lambda item: (item['country'], item['city'].casefold())),
               'employment_types': settings.search_preferences.employment_types,
               'working_languages': [LANGUAGES[value] for value in settings.search_preferences.languages]}
    if settings.search_preferences.contract_duration != 'any':
        context['contract_duration'] = settings.search_preferences.contract_duration
    if setup.remote.enabled and setup.remote_excluded_countries:
        context['remote_excluded_countries'] = setup.remote_excluded_countries
    return context


def split_values(value):
    return [part.strip() for part in str(value).split(',') if part.strip()]


def merge(settings, data, section):
    values = settings.search_preferences.model_dump()
    if section != 'search':
        return settings.search_preferences
    if data.get('search_options_present') == '1':
        values['employment_types'] = data.getlist('employment_types')
    if 'contract_duration' in data:
        values['contract_duration'] = str(data['contract_duration']).strip()
    if data.get('language_selector_present') == '1':
        values['languages'] = data.getlist('languages')
    if 'breadth' in data:
        values['breadth'] = str(data['breadth']).strip()
    return SearchPreferences.model_validate(values)


def form_draft(settings, data, section):
    values = settings.search_preferences.model_dump()
    if section == 'search':
        if data.get('search_options_present') == '1':
            values['employment_types'] = data.getlist('employment_types')
        if 'contract_duration' in data:
            values['contract_duration'] = str(data['contract_duration']).strip()
        if data.get('language_selector_present') == '1':
            values['languages'] = data.getlist('languages')
        if 'breadth' in data:
            values['breadth'] = str(data['breadth'])
    values['selected_languages'] = values['languages']
    return values
