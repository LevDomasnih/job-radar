"""Current CV-backed dashboard profile and section-scoped editing."""
from job_radar.platform.models import Settings

PROFILE_SECTIONS = ('cv', 'target-role', 'experience', 'skills', 'education', 'filtering')
PREFERENCE_FIELDS = {
    'profile': ('target_roles',),
    'location': ('country', 'work_preferences'),
    'search': ('search_notes', 'queue_max_age_days', 'queue_fresh_days'),
    'compensation': ('currency', 'salary_min', 'equity_expected'),
    'products': ('product_interests', 'product_anti_interests'),
    'weights': ('equity_weight',),
    'cv': (),
    'experience': ('background',),
    'skills': ('additional_skills',),
    'target-role': ('target_roles',),
    'education': ('education',),
    'filtering': ('filtering_notes',),
}
PREFERENCE_PATHS = {'/preferences': 'profile', '/weights': 'weights',
    **{'/preferences/'+section: section for section in ('location', 'search', 'compensation', 'products', *PROFILE_SECTIONS)}}
PROFILE_FIELDS = ('target_roles',)


def update_profile(values, data, *, setup=False, fields=PROFILE_FIELDS):
    for key in fields:
        if key in data:
            values[key] = str(data[key]).strip()
    result = Settings.model_validate(values)
    if 'target_roles' in fields and 'target_roles' in data and len(result.target_roles.strip()) < 3:
        raise ValueError('Describe the roles or work you want next.')
    if setup and not ready(result):
        raise ValueError('Upload a CV and describe the roles you want before continuing.')
    return result


def ready(settings):
    return settings.cv_context is not None and len(settings.target_roles.strip()) >= 3


def needs_cv(settings):
    return not ready(settings)
