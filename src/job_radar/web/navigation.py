"""Validated local destinations shared by login, inbox links and POST redirects."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

INBOX_KEYS = {'q','label','view','sort','segment','after','page'}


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
    if path not in {'/','/overview','/searches','/runs','/applications','/companies','/preferences','/criteria','/connections','/account','/setup','/admin'} and not re.fullmatch(r'/jobs/[0-9]{1,10}(?:/evaluations/[0-9]{1,10}/view)?|/companies/[0-9]{1,10}|/runs/'+uuid,path):
        return default
    allowed = INBOX_KEYS if path=='/' else {'view','stage','q','after','before','page'} if path=='/applications' else {'view','q','page','period'} if path=='/admin' else {'q','page'} if path=='/companies' else {'view','status','mode','after','before','page'} if path=='/runs' else {'job','page'} if path.startswith('/runs/') else {'section'} if path=='/connections' else set()
    pairs=parse_qsl(url.query,keep_blank_values=False)
    if len(pairs)>10 or any(k not in allowed or len(v)>400 for k,v in pairs):
        return default
    if len({k for k,v in pairs})!=len(pairs):
        return default
    if url.fragment and not re.fullmatch(r'job-[0-9]{1,10}|application|marks|evaluation-queue|weights',url.fragment):
        return default
    result=path+('?' + urlencode(pairs) if pairs else '')
    fragment=url.fragment
    if path.startswith('/runs/') and any(k=='job' and v.isdigit() for k,v in pairs) and not fragment:
        fragment='job-'+str(int(dict(pairs)['job']))
    return result+('#'+fragment if fragment else '')


def inbox_url(query='', **updates):
    pairs={k:v[:200] for k,v in parse_qsl(query) if k in INBOX_KEYS}
    pairs.update({k:str(v) for k,v in updates.items() if k in INBOX_KEYS and v is not None})
    pairs={k:v for k,v in pairs.items() if v}
    return destination('/'+('?' + urlencode(pairs) if pairs else ''))
