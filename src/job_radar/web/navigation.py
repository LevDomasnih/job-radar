"""Validated local destinations shared by login, inbox links and POST redirects."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

INBOX_KEYS = {'q','label','view','sort','segment','after','page','decision'}


def destination(value, default='/'):
    if not isinstance(value,str) or len(value)>2400 or any(ord(c)<32 for c in value) or '\\' in value:
        return default
    try:
        url=urlsplit(value)
    except ValueError:
        return default
    if url.scheme or url.netloc or not value.startswith('/') or value.startswith('//') or '%' in url.path:
        return default
    path=url.path
    uuid=r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    if path not in {'/','/matches','/tracking','/tracking/new','/overview','/searches','/searches/presets','/searches/from-profile','/searches/advanced','/runs','/applications','/companies','/position-notes','/preferences','/preferences/location','/preferences/search','/preferences/compensation','/preferences/products','/weights','/criteria','/connections','/schedule','/evaluation','/budget','/account','/exports','/setup','/how-it-works','/admin','/oauth/consent'} and not re.fullmatch(r'/tracking/[0-9]{1,10}(?:/evaluation)?|/preferences/(?:cv|experience|skills|target-role|education|filtering)|/jobs/[0-9]{1,10}(?:/evaluations/[0-9]{1,10}/view)?|/companies/[0-9]{1,10}|/runs/'+uuid,path):
        return default
    allowed = INBOX_KEYS if path in {'/','/matches'} else {'view','stage','q','after','before','page'} if path in {'/applications','/tracking'} else {'view','q','page','period'} if path=='/admin' else {'q','page'} if path in {'/companies','/position-notes'} else {'view','status','mode','after','before','page'} if path=='/runs' else {'suggestion','advanced','choose'} if path=='/searches' else {'suggestion'} if path in {'/searches/from-profile','/searches/advanced'} else {'job','page'} if path.startswith('/runs/') else {'section'} if path in {'/connections','/evaluation'} else {'request'} if path=='/oauth/consent' else {'from'} if re.fullmatch(r'/(?:jobs/[0-9]{1,10}|tracking/[0-9]{1,10}(?:/evaluation)?)',path) else set()
    pairs=parse_qsl(url.query,keep_blank_values=False)
    if len(pairs)>10 or any(k not in allowed or len(v)>(1800 if k=='from' else 400) for k,v in pairs):
        return default
    if len({k for k,v in pairs})!=len(pairs):
        return default
    if any(k=='suggestion' and not re.fullmatch(uuid,v) or path=='/searches' and k in {'advanced','choose'} and v!='1' for k,v in pairs):
        return default
    if any(k=='request' and not re.fullmatch(r'[A-Za-z0-9_-]{20,100}',v) for k,v in pairs):
        return default
    if any(k=='decision' and v not in {'waiting', 'all'} for k,v in pairs):
        return default
    if any(k=='from' and not list_destination(v, '') for k,v in pairs):
        return default
    if url.fragment and not re.fullmatch(r'job-[0-9]{1,10}|application|marks|position-notes|company-notes|evaluation-queue|weights|search-suggestions|search-advanced|search-api|search-customization|search-start|search-starters|posting-age',url.fragment):
        return default
    result=path+('?' + urlencode(pairs) if pairs else '')
    fragment=url.fragment
    if path.startswith('/runs/') and any(k=='job' and v.isdigit() for k,v in pairs) and not fragment:
        fragment='job-'+str(int(dict(pairs)['job']))
    return result+('#'+fragment if fragment else '')


def opportunities_url(path, query='', **updates):
    if path not in {'/', '/matches'}:
        raise ValueError('Choose an opportunity workspace')
    pairs={k:v[:200] for k,v in parse_qsl(query) if k in INBOX_KEYS}
    pairs.update({k:str(v) for k,v in updates.items() if k in INBOX_KEYS and v is not None})
    pairs={k:v for k,v in pairs.items() if v}
    return destination(path+('?' + urlencode(pairs) if pairs else ''))


def inbox_url(query='', **updates):
    return opportunities_url('/', query, **updates)


def list_destination(value, default='/'):
    try:
        if not isinstance(value, str) or (urlsplit(value).path not in {'/', '/matches', '/tracking', '/applications','/position-notes'} and not re.fullmatch(r'/companies/[0-9]{1,10}',urlsplit(value).path)):
            return default
    except ValueError:
        return default
    return destination(value, default)


def job_url(job_id, back_to='/'):
    context = list_destination(back_to)
    return '/jobs/'+str(job_id)+('?' + urlencode({'from': context}) if urlsplit(context).path != '/' else '')


def detail_destination(value, job_id):
    target = destination(value, '')
    return target if urlsplit(target).path == '/jobs/'+str(job_id) else '/jobs/'+str(job_id)


def application_url(record, back_to='/tracking'):
    return '/tracking/'+str(record['id'])+'?'+urlencode({'from': list_destination(back_to, '/tracking')})


def application_destination(value, application_id):
    target=destination(value,'')
    return target if urlsplit(target).path=='/tracking/'+str(application_id) else '/tracking/'+str(application_id)
