"""Explicit profile editing; no title taxonomy, inferred grades or automatic searches."""
from job_radar.platform.models import Settings

EDUCATION_FIELDS = ('education', 'education_institutions', 'education_focus', 'education_interests')
PROFILE_EDIT_FIELDS = ('current_title', 'background', 'target_roles', 'filtering_notes', *EDUCATION_FIELDS)
PREFERENCE_FIELDS = {
    'profile': PROFILE_EDIT_FIELDS,
    'location': ('country', 'work_preferences'),
    'search': ('search_notes',),
    'compensation': ('currency', 'salary_min', 'equity_expected'),
    'products': ('product_interests', 'product_anti_interests'),
    'weights': ('minimum_coverage', 'equity_weight'),
}
PREFERENCE_PATHS = {'/preferences': 'profile', '/weights': 'weights',
                    **{'/preferences/'+s: s for s in ('location', 'search', 'compensation', 'products')}}
PROFILE_FIELDS = (*PROFILE_EDIT_FIELDS, 'work_preferences', 'country', 'currency', 'salary_min', 'product_interests')


def update_profile(values, data, *, setup=False, fields=PROFILE_FIELDS):
    """Preserve unrelated settings and legacy clients; validate new profile forms.

    A new form explicitly opts into version 2. Once opted in, omitting its marker
    cannot downgrade the profile or bypass required experience/expectations.
    """
    structured = setup or values['profile_version'] == 2 or data.get('profile_version') == '2'
    for key in fields:
        if key in data:
            values[key] = str(data[key]).strip() if key != 'salary_min' else data[key]
    if structured:
        if len(values['background'].strip()) < 10:
            raise ValueError('Describe your experience and skills.')
        if len(values['target_roles'].strip()) < 3:
            raise ValueError('Describe the roles or work you want next.')
        values['profile_version'] = 2
    return Settings.model_validate(values)
