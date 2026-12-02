"""Bounded historical queries with owner checks and stable ordering."""
import json
from datetime import date
from urllib.parse import urlencode

VIEWS={'all':'Recent activity','runs':'Runs','email':'Email','telegram':'Telegram','usage':'AI usage'}
STATUSES={
    'runs':('queued','running','cancel_requested','complete','partial','failed','cancelled','interrupted'),
    'email':('queued','sending','sent','uncertain','failed','cancelled'),
    'telegram':('queued','sending','sent','uncertain','failed','cancelled'),
    'usage':('reserved','complete','failed','uncertain','usage_partial','usage_unknown'),
}
PAGE_SIZE=20


def filters(query):
    view=query.get('view','all')
    if view not in VIEWS:view='all'
    result={'view':view,'status':query.get('status',''),'mode':query.get('mode',''),'after':'','before':''}
    if result['status'] not in STATUSES.get(view,()):result['status']=''
    if view!='runs' or result['mode'] not in {'pipeline','collect','evaluate','notify','suggest_searches'}:result['mode']=''
    for name in ('after','before'):
        value=query.get(name,'')
        if value:
            try:
                if date.fromisoformat(value).isoformat()!=value:raise ValueError
            except ValueError:raise ValueError('Use dates in YYYY-MM-DD format.') from None
            result[name]=value
    if result['after'] and result['before'] and result['after']>result['before']:
        raise ValueError('The start date must be on or before the end date.')
    return result


def browse(store,user_id,kind,selection,page=1):
    where=['x.user_id=?'];args=[user_id]
    for name,op in (('after','>='),('before','<=')):
        if selection[name]:where.append(f'substr(x.created_at,1,10){op}?');args.append(selection[name])
    if kind==selection['view'] and selection['status']:
        where.append('x.status=?');args.append(selection['status'])
    if kind=='runs' and selection['mode']:
        where.append('x.mode=?');args.append(selection['mode'])
    if kind=='runs':
        source='app_runs x'
        projection=(
            'x.id,x.user_id,x.mode,x.status,x.target_job_id,x.created_at,x.started_at,x.ended_at,'
            'x.heartbeat,x.progress_json,x.error,x.retry_delivery_id,x.retry_ai,'
            '(SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0) FROM usage_ledger l WHERE l.run_id=x.id AND l.user_id=x.user_id) AS cost'
        )
    elif kind in {'email','telegram'}:
        source=('email_deliveries' if kind=='email' else 'deliveries')+' x JOIN app_runs r ON r.id=x.run_id AND r.user_id=x.user_id'
        projection='x.id,x.run_id,x.status,x.created_at,r.status AS run_status'+(',x.error_code' if kind=='email' else ',x.message_id')
    else:
        source='usage_ledger x'
        projection='x.id,x.run_id,x.provider,x.status,x.reserved_usd,x.charged_usd,x.input_tokens,x.output_tokens,x.created_at'
    clause=' WHERE '+' AND '.join(where)
    total=store.db.execute('SELECT count(*) FROM '+source+clause,args).fetchone()[0]
    pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE)
    page=min(max(1,page),pages)
    rows=[dict(r) for r in store.db.execute('SELECT '+projection+' FROM '+source+clause+' ORDER BY x.created_at DESC,x.id DESC LIMIT ? OFFSET ?',(*args,PAGE_SIZE,(page-1)*PAGE_SIZE))]
    if kind=='runs':
        for row in rows:row['progress']=json.loads(row['progress_json'])
    def link(number):
        return '/runs?'+urlencode({k:v for k,v in selection.items() if v}|{'view':kind,'page':number})
    return {'rows':rows,'total':total,'page':page,'pages':pages,'previous':link(page-1),'next':link(page+1),'all':link(1)}
