"""Explicit destination alternatives and country-owned sponsorship choices."""
from . import locations as loc

MAX_DESTINATIONS=101


def count(data):
    text=str(data.get('destination_count',''))
    if not text.isascii() or not text.isdecimal() or len(text)>3 or not 0<=int(text)<=MAX_DESTINATIONS:
        raise ValueError('Keep between one and 101 destinations.')
    return int(text)


def rows(data):
    return [{key:str(data.get(f'dest_{i}_{key}','')) for key in ('country','city','relocation')} |
        {mode:data.get(f'dest_{i}_{mode}')=='on' for mode in loc.MODES} for i in range(count(data))]


def blank():
    return {'country':'','city':'','remote':False,'hybrid':False,'onsite':False,'relocation':'unspecified'}


def codes(data):
    values=list(data.getlist('remote_excluded_country')) if hasattr(data,'getlist') else list(data.get('remote_excluded_country',[]))
    if value:=str(data.get('excluded_country_add','')).strip():values.append(value)
    if len(values)>50:raise ValueError('Choose up to 50 excluded remote work countries.')
    return [loc.country(value) for value in values]


def city(value,code):
    text=str(value).strip()
    if not text:return ''
    parsed=loc.parse_places(text)
    if parsed['anywhere'] or len(parsed['places'])!=1 or parsed['places'][0].kind!='city':
        raise ValueError('Enter a city name or leave it blank for the whole country.')
    place=parsed['places'][0]
    if place.country and place.country!=code:raise ValueError('The city must belong to its selected country.')
    return place.value


def from_form(data):
    base=loc.country(data.get('country',''))
    simple=data.get('location_editor_version')=='4'
    destinations=[]
    for row in rows(data):
        if not row['country'].strip() and not row['city'].strip() and not any(row[m] for m in loc.MODES) and (simple or row['relocation'] in {'','unspecified'}):continue
        if not row['country'].strip():raise ValueError('Choose a country for each nonempty destination.')
        country=loc.country(row['country'])
        destinations.append(loc.Destination(country=country,city=city(row['city'],country),
            modes=[m for m in loc.MODES if row[m]],relocation='unspecified' if simple else row['relocation'] or 'unspecified'))
    countries={d.country for d in destinations}
    if not simple and hasattr(data,'getlist') and any(len(data.getlist('sponsor_'+code))>1 for code in countries):
        raise ValueError('Choose sponsorship once per country.')
    sponsorship={} if simple else {code:str(data.get('sponsor_'+code,'unspecified')) for code in countries}
    return loc.WorkLocations(base_city=city(data.get('base_city',''),base),
        remote_excluded_countries=codes(data),destinations=destinations,sponsorship=sponsorship,simple_destinations=simple)


def draft(settings,data=None,rules=None):
    data=data or {}
    policy=settings.location_setup
    from .search_preferences import effective
    preferences=effective(settings)
    result={'base_city':policy.base_city if policy else '', 'destinations':[],
        'sponsorship':dict(policy.sponsorship) if policy else {},
        'excluded':list(policy.remote_excluded_countries) if policy else [],
        'legacy_remote_scope':False,
        'legacy_eligibility':bool(policy and policy.destinations is not None and not policy.simple_destinations and
            (any(d.relocation!='unspecified' for d in policy.destinations) or any(v!='unspecified' for v in policy.sponsorship.values()))) or
            bool(not (policy and policy.destinations is not None) and (preferences.relocation!='unspecified' or preferences.visa_sponsorship!='unspecified'))}
    if policy and policy.destinations is not None:
        for d in policy.destinations:
            result['destinations'].append({'country':loc.COUNTRIES[d.country],'city':d.city,'relocation':d.relocation,
                **{mode:mode in d.modes for mode in loc.MODES}})
    else:
        old=loc.editor_draft(settings,data,rules=rules)
        result['base_city']=old['base_city']
        if old['remote_excluded_countries']:
            try:result['excluded']=[loc.country(v) for v in old['remote_excluded_countries'].split(';') if v.strip()]
            except ValueError:result['excluded_country_add']=old['remote_excluded_countries']
        result['legacy_remote_scope']=old['legacy_remote_scope']
        combined={}
        def add(country,city,modes,label=''):
            key=(country,city.casefold(),label)
            row=combined.setdefault(key,{'country':country,'city':city,'relocation':str(data.get('relocation',preferences.relocation)),'legacy_label':label,
                **{m:False for m in loc.MODES}})
            for mode in modes:row[mode]=True
        base=str(data.get('country',settings.country))
        try:base=loc.COUNTRIES[loc.country(base)]
        except ValueError:pass
        base_city=old['base_city']
        try:base_city=city(base_city,loc.country(base))
        except ValueError:pass
        if old['remote_enabled']:add(base,base_city,['remote'])
        for row in old['offices']:
            if not row['place']:continue
            modes=[m for m in ('hybrid','onsite') if row[m]]
            try:
                parsed=loc.parse_places(row['place'])
                for p in parsed['places']:
                    if p.kind=='country':add(loc.COUNTRIES[p.value],'',modes)
                    elif p.kind=='city':add(loc.COUNTRIES.get(p.country,''),p.value,modes)
                    else:add('','',modes,p.label())
                if parsed['anywhere']:add('','',modes,'Worldwide')
            except ValueError:add('','',modes,row['place'])
        result['destinations']=list(combined.values())
        if data.get('action')=='add_office':result['destinations'].append(blank())
        for row in result['destinations']:
            try:result['sponsorship'][loc.country(row['country'])]=str(data.get('visa_sponsorship',preferences.visa_sponsorship))
            except ValueError:pass
    if data.get('location_editor_version') in {'3','4'}:
        result['base_city']=str(data.get('base_city',''))
        try:result['destinations']=rows(data)
        except ValueError:pass
        # Keep a safe unvalidated draft, including incomplete country choices.
        raw=data.getlist('remote_excluded_country') if hasattr(data,'getlist') else data.get('remote_excluded_country',[])
        result['excluded']=[str(c) for c in raw if str(c) in loc.COUNTRIES][:50]
        result['excluded_country_add']=str(data.get('excluded_country_add',''))
        result['sponsorship'].update({k.removeprefix('sponsor_'):str(v) for k,v in data.items() if k.startswith('sponsor_') and k.removeprefix('sponsor_') in loc.COUNTRIES})
    if not result['destinations']:result['destinations']=[blank()]
    active={}
    for row in result['destinations']:
        try:
            code=loc.country(row['country']);active[code]=loc.COUNTRIES[code]
        except ValueError:pass
    result['countries']=dict(sorted(active.items(),key=lambda item:list(loc.COUNTRIES).index(item[0])))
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
