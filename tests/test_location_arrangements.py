import httpx
import pytest
from fastapi.testclient import TestClient
from job_radar.web.app import create_app
from test_dashboard import platform, sign_in
@pytest.mark.parametrize('value',[
    {'data':[{'value':'Berlin','country':'de'}]}, {'data':[]},
    {'data':[{'value':'<script>bad</script>','country':'xx'}]}, {'error':'upstream private diagnostic'},
])
def test_autocomplete_is_authenticated_bounded_safe_and_optional(platform,monkeypatch,value):
    db,key,*_=platform
    import job_radar.web.location_routes as routes
    original=httpx.AsyncClient
    async def handler(request):
        assert str(request.url).startswith('https://freehire.me/api/v1/geo/cities?')
        assert 'authorization' not in request.headers
        return httpx.Response(200,json=value)
    monkeypatch.setattr(routes.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with TestClient(create_app(db,key)) as client:
        assert client.get('/locations/suggest?q=Ber',follow_redirects=False).status_code==303
        sign_in(client)
        assert client.get('/locations/suggest?q=x').status_code==400
        result=client.get('/locations/suggest?q=Ber')
        assert result.status_code==200 and result.headers['cache-control']=='no-store'
        assert 'upstream private' not in result.text and '<script>' not in result.text
        expected=['Berlin · Germany'] if value.get('data')==[{'value':'Berlin','country':'de'}] else []
        assert result.json()['cities']==expected


@pytest.mark.parametrize('mode',['transport','redirect','oversized','invalid_json'])
def test_autocomplete_does_not_retry_follow_redirects_or_return_untrusted_bodies(platform,monkeypatch,mode):
    import job_radar.web.location_routes as routes
    db,key,*_=platform;original=httpx.AsyncClient;calls=[]
    async def handler(request):
        calls.append(request)
        if mode=='transport':raise httpx.ReadTimeout('private provider diagnostic')
        if mode=='redirect':return httpx.Response(302,headers={'location':'https://untrusted.example/'})
        return httpx.Response(200,content=b'x'*65537 if mode=='oversized' else b'<html>private provider diagnostic</html>')
    monkeypatch.setattr(routes.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with TestClient(create_app(db,key)) as client:
        sign_in(client)
        value=client.get('/locations/suggest?q=Berlin')
        assert value.json()=={'cities':[],'available':False} and len(calls)==1
        assert client.get('/preferences/location').status_code==200
