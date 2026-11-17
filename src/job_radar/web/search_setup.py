"""Read-only descriptions of the saved collection plan, never an editor draft."""
from job_radar.platform import discovery, search_preferences
from job_radar.platform.locations import COUNTRIES, MODES


def names(values, catalog):
    return ', '.join(catalog.get(value, value) for value in values)


def places(values):
    return '; '.join(values[:3]) + (f'; +{len(values)-3} more' if len(values)>3 else '')


def current_search(settings):
    result={'roles':[],'paused':[],'locations':[]}
    entries=discovery.role_searches(settings.searches)
    for entry in entries:
        languages=settings.search_preferences.languages
        details=[{'title':'Job titles','title,description':'Titles and descriptions',
                  'title,company,description,location':'All searchable text'}[entry.fields]]
        if entry.employment_types:details.append(names(entry.employment_types,search_preferences.EMPLOYMENT))
        if languages:details.append(names(languages,search_preferences.LANGUAGES))
        if entry.seniority:
            details.append('Career tags: '+', '.join(s.replace('_',' ').capitalize() for s in entry.seniority)+(' + unspecified' if entry.include_unspecified else ''))
        if entry.categories:details.append('Categories: '+', '.join(c.replace('_',' ').capitalize() for c in entry.categories))
        result['roles' if entry.enabled else 'paused'].append({'name':entry.name,'details':' · '.join(details)})
    setup=settings.location_setup
    shared_office=(setup.hybrid.enabled and setup.onsite.enabled and
        setup.hybrid.anywhere==setup.onsite.anywhere and setup.hybrid.places==setup.onsite.places)
    for mode,title in MODES.items():
        arrangement=getattr(setup,mode)
        if not arrangement.enabled:continue
        if shared_office and mode=='onsite':continue
        if shared_office and mode=='hybrid':title='Hybrid or office'
        if mode=='remote':
            text='From '+places([d.place().label() for d in setup.destinations if 'remote' in d.modes])
        else:text=places([p.label() for p in arrangement.places]) if not arrangement.anywhere else 'Worldwide'
        result['locations'].append({'name':title,'value':text})
    if setup.remote.enabled and setup.remote_excluded_countries:
        result['locations'].append({'name':'Remote exclusions','value':places([COUNTRIES.get(c,c) for c in setup.remote_excluded_countries])})
    return result
