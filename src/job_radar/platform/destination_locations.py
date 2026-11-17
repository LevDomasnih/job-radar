"""Bounded destination editing with native draft-only actions."""
from . import locations as loc

MAX_DESTINATIONS=101


def count(data):
    text=str(data.get('destination_count',''))
    if not text.isascii() or not text.isdecimal() or len(text)>3 or not 0<=int(text)<=MAX_DESTINATIONS:
        raise ValueError('Keep between one and 101 destinations.')
    return int(text)


def rows(data):
    return [{key:str(data.get(f'dest_{i}_{key}','')) for key in ('country','city')} |
        {mode:data.get(f'dest_{i}_{mode}')=='on' for mode in loc.MODES} for i in range(count(data))]


def blank():
    return {'country':'','city':'','remote':False,'hybrid':False,'onsite':False}


def codes(data):
    values=list(data.getlist('remote_excluded_country')) if hasattr(data,'getlist') else list(data.get('remote_excluded_country',[]))
    if value:=str(data.get('excluded_country_add','')).strip():values.append(value)
    if len(values)>50:raise ValueError('Choose up to 50 excluded remote work countries.')
    return [loc.country(value) for value in values]


def city(value,code):
    text=str(value).strip()
    if not text:return ''
    name, separator, base = text.partition('·')
    if separator and loc.country(base.strip()) != code:
        raise ValueError('The city must belong to its selected country.')
    return loc.Place(kind='city', value=name.strip(), country=code).value


def from_form(data):
    base = loc.country(data.get('country', ''))
    destinations = []
    for row in rows(data):
        if not row['country'].strip() and not row['city'].strip() and not any(row[mode] for mode in loc.MODES):
            continue
        code = loc.country(row['country'])
        destinations.append(loc.Destination(country=code, city=city(row['city'], code),
                                            modes=[mode for mode in loc.MODES if row[mode]]))
    return loc.WorkLocations(base_city=city(data.get('base_city', ''), base),
                             remote_excluded_countries=codes(data), destinations=destinations)


def draft(settings, data=None):
    data = data or {}
    policy = settings.location_setup
    result = {'base_city': policy.base_city, 'excluded': policy.remote_excluded_countries,
              'destinations': [{'country': loc.COUNTRIES[destination.country], 'city': destination.city,
                                **{mode: mode in destination.modes for mode in loc.MODES}}
                               for destination in policy.destinations]}
    if 'destination_count' in data:
        result['base_city'] = str(data.get('base_city', ''))
        try:
            result['destinations'] = rows(data)
        except ValueError:
            pass
        excluded = data.getlist('remote_excluded_country') if hasattr(data, 'getlist') else data.get('remote_excluded_country', [])
        result['excluded'] = [str(code) for code in excluded if str(code) in loc.COUNTRIES][:50]
        result['excluded_country_add'] = str(data.get('excluded_country_add', ''))
    if not result['destinations']:
        result['destinations'] = [blank()]
    return result


def edit(data,action):
    """Native draft-only actions retain repeated chip fields and other edits."""
    from starlette.datastructures import FormData
    values=list(data.multi_items())
    if action in {'add_destination','update_destinations'} or action.startswith('remove_destination:'):
        items=rows(data)
        if action=='add_destination' and len(items)<MAX_DESTINATIONS:items.append(blank())
        elif action.startswith('remove_destination:'):
            index=action.partition(':')[2]
            if not index.isascii() or not index.isdecimal() or len(index)>3 or int(index)>=len(items):raise ValueError('Choose an existing destination.')
            items.pop(int(index))
        elif action!='update_destinations':raise ValueError('Keep up to 101 destinations.')
        values=[(k,v) for k,v in values if not k.startswith('dest_') and k!='destination_count']
        values.append(('destination_count',str(len(items))))
        for i,row in enumerate(items):
            for key,value in row.items():
                if key in loc.MODES:
                    if value:values.append((f'dest_{i}_{key}','on'))
                else:values.append((f'dest_{i}_{key}',value))
    elif action=='add_exclusion':
        excluded=codes(data)
        if len(set(excluded))!=len(excluded):raise ValueError('That country is already selected.')
        values=[(k,v) for k,v in values if k not in {'remote_excluded_country','excluded_country_add'}]
        values.extend(('remote_excluded_country',code) for code in excluded)
    else:raise ValueError('Choose a valid location action.')
    return FormData(values)
