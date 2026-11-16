"""Explicit profile editing; no title taxonomy, inferred grades or automatic searches."""
from job_radar.platform.models import Settings

EDUCATION_FIELDS = ('education', 'education_institutions', 'education_focus', 'education_interests')
PROFILE_EDIT_FIELDS = ('current_title', 'background', 'target_roles', 'filtering_notes', *EDUCATION_FIELDS)
PROFILE_SECTIONS = ('cv', 'target-role', 'experience', 'skills', 'education', 'filtering')
PREFERENCE_FIELDS = {
    'profile': PROFILE_EDIT_FIELDS,
    'location': ('country', 'work_preferences'),
    'search': ('search_notes',),
    'compensation': ('currency', 'salary_min', 'equity_expected'),
    'products': ('product_interests', 'product_anti_interests'),
    'weights': ('minimum_coverage', 'equity_weight'),
    'cv': (),
    'experience': ('background',),
    'skills': ('additional_skills',),
    'target-role': ('target_roles',),
    'education': ('education',),
    'filtering': ('filtering_notes',),
}
PREFERENCE_PATHS = {'/preferences': 'profile', '/weights': 'weights',
                    **{'/preferences/'+s: s for s in ('location', 'search', 'compensation', 'products', *PROFILE_SECTIONS)}}
PROFILE_FIELDS = (*PROFILE_EDIT_FIELDS, 'work_preferences', 'country', 'currency', 'salary_min', 'product_interests')


def education_text(settings):
    """Present old structured additions together without writing on a GET."""
    parts = [settings.education] if settings.education else []
    for field, label in (('education_institutions', 'Institutions'), ('education_focus', 'Focus'), ('education_interests', 'Interests')):
        if value := getattr(settings, field):
            parts.append(label+': '+value)
    return '\n\n'.join(parts)


def update_profile(values, data, *, setup=False, fields=PROFILE_FIELDS):
    """Preserve unrelated settings and legacy clients; validate new profile forms.

    New section forms opt into the CV profile. Once adopted, omitting its marker
    cannot downgrade the profile or bypass the CV/target-role requirements.
    """
    cv_profile = values['profile_version'] == 3 or data.get('profile_version') == '3'
    structured = setup or values['profile_version'] == 2 or data.get('profile_version') == '2'
    for key in fields:
        if key in data:
            values[key] = str(data[key]).strip() if key != 'salary_min' else data[key]
    if cv_profile:
        values['profile_version'] = 3
        result = Settings.model_validate(values)
        if setup and not ready(result):
            raise ValueError('Upload a CV and describe the roles you want before continuing.')
        if 'target_roles' in fields and 'target_roles' in data and len(result.target_roles.strip()) < 3:
            raise ValueError('Describe the roles or work you want next.')
        return result
    if structured:
        if len(values['background'].strip()) < 10:
            raise ValueError('Describe your experience and skills.')
        if len(values['target_roles'].strip()) < 3:
            raise ValueError('Describe the roles or work you want next.')
        values['profile_version'] = 2
    return Settings.model_validate(values)


def ready(settings):
    return (settings.cv_context is not None if settings.profile_version == 3 else len(settings.background.strip()) >= 10) and len(settings.target_roles.strip()) >= 3


def needs_cv(settings):
    return settings.profile_version == 3 and not ready(settings)
