"""Google authorization-code sign-in: PKCE, browser-bound state and verified OIDC."""
import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass,field
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from cryptography.fernet import InvalidToken

from job_radar.platform.accounts import email_address
from job_radar.platform.provider_protocol import object_json
from job_radar.platform.security import digest

CALLBACK='/auth/google/callback'
SCOPES='openid email'
TOKEN_URL='https://oauth2.googleapis.com/token'
KEYS_URL='https://www.googleapis.com/oauth2/v3/certs'
TOTAL_TIMEOUT=20
MAX_RESPONSE=65536


class GoogleError(ValueError):
    """Fixed public messages only; upstream tokens, bodies and URLs never escape."""


@dataclass(frozen=True)
class Config:
    client_id:str
    client_secret:str=field(repr=False)
    origin:str

    @classmethod
    def environment(cls,origin):
        client_id=os.getenv('GOOGLE_CLIENT_ID','').strip()
        secret=os.getenv('GOOGLE_CLIENT_SECRET','').strip()
        if not client_id or not secret:
            return None
        parsed=urlsplit(origin)
        if (not re.fullmatch(r'[A-Za-z0-9._-]+\.apps\.googleusercontent\.com',client_id)
            or not 1<=len(secret)<=4000 or any(ord(c)<33 or ord(c)>126 for c in secret) or any(ord(c)<33 or ord(c)>126 for c in origin)
            or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'','/'}
            or not parsed.netloc or parsed.scheme!='https' and not (parsed.scheme=='http' and parsed.hostname in {'localhost','127.0.0.1'})):
            raise ValueError('Invalid Google sign-in configuration; use a fixed HTTPS origin or loopback development origin')
        return cls(client_id,secret,origin.rstrip('/'))

    @property
    def callback(self):return self.origin+CALLBACK

    @property
    def fingerprint(self):return digest(self.client_id+'\n'+self.client_secret+'\n'+self.callback)


def cookie_name(state):
    return 'jr_oauth_'+digest(state)[:16]


def start(store,vault,config,action,next_url,trusted=False,user=None,invite_hash=None):
    state,browser,nonce,verifier=[secrets.token_urlsafe(32) for _ in range(4)]
    stamp=time.time()
    encrypted=vault.fernet.encrypt(json.dumps(['google-pkce',digest(state),verifier]).encode()).decode()
    with store.db:
        store.db.execute('DELETE FROM oauth_transactions WHERE expires_at<=?',(stamp,))
        store.db.execute('INSERT INTO oauth_transactions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (digest(state),digest(browser),digest(nonce),encrypted,config.fingerprint,action,user['id'] if user else None,user.get('session_id') if user else None,next_url,int(trusted),invite_hash,stamp,stamp+600))
    parameters={'client_id':config.client_id,'redirect_uri':config.callback,'response_type':'code','scope':SCOPES,
                'state':state,'nonce':nonce,'code_challenge':base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode(),
                'code_challenge_method':'S256','prompt':'select_account'}
    return 'https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(parameters),cookie_name(state),browser


def claim(store,vault,config,state,browser,user=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',state or '') or not re.fullmatch(r'[A-Za-z0-9_-]{43}',browser or ''):
        raise GoogleError('Google sign-in expired or belongs to another browser. Start again.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        row=store.db.execute('SELECT * FROM oauth_transactions WHERE state_hash=?',(digest(state),)).fetchone()
        if not row or row['expires_at']<=time.time() or not secrets.compare_digest(row['browser_hash'],digest(browser)) or row['client_hash']!=config.fingerprint:
            raise GoogleError('Google sign-in expired or belongs to another browser. Start again.')
        if row['action']!='signin' and (not user or user['id']!=row['user_id'] or user.get('session_id')!=row['device_id']):
            raise GoogleError('Sign in again before connecting or confirming Google.')
        store.db.execute('DELETE FROM oauth_transactions WHERE state_hash=?',(digest(state),))
    try:
        purpose,bound,verifier=json.loads(vault.fernet.decrypt(row['verifier'].encode(),ttl=600))
        if purpose!='google-pkce' or bound!=digest(state):raise ValueError
        return dict(row)|{'verifier':verifier}
    except (InvalidToken,ValueError,TypeError):
        raise GoogleError('Google sign-in expired. Start again.') from None


async def response_json(client,method,url,**kwargs):
    async with client.stream(method,url,headers={'Accept-Encoding':'identity'},**kwargs) as response:
        if response.status_code!=200 or response.headers.get('content-encoding','identity').lower() not in {'','identity'}:
            raise GoogleError('Google sign-in is temporarily unavailable. Try again.')
        content=bytearray()
        if response.is_stream_consumed:
            if len(response.content)>MAX_RESPONSE:raise ValueError
            content.extend(response.content)
        else:
            async for chunk in response.aiter_raw(chunk_size=8192):
                if len(content)+len(chunk)>MAX_RESPONSE:raise ValueError
                content.extend(chunk)
        return object_json(content.decode('utf-8')),response.headers


class GoogleClient:
    def __init__(self,config):
        self.config=config
        self.transport=None  # Only replaced by an explicit offline test transport.
        self.keys={}
        self.keys_until=0
        self.fetched_at=0
        self.lock=asyncio.Lock()

    async def signing_key(self,client,kid):
        async with self.lock:
            stamp=time.time()
            if stamp>=self.keys_until or kid not in self.keys and stamp-self.fetched_at>=60:
                body,headers=await response_json(client,'GET',KEYS_URL)
                keys=body.get('keys')
                if not isinstance(keys,list) or not 1<=len(keys)<=20:raise ValueError
                parsed={}
                for item in keys:
                    if not isinstance(item,dict) or item.get('kty')!='RSA' or item.get('use','sig')!='sig' or item.get('alg','RS256')!='RS256':continue
                    key=jwt.PyJWK.from_dict(item,algorithm='RS256').key
                    name=item.get('kid')
                    if not isinstance(name,str) or name in parsed or not 2048<=key.key_size<=8192:raise ValueError
                    parsed[name]=key
                if not parsed:raise ValueError
                ttl=re.search(r'(?:^|,)\s*max-age=(\d{1,8})(?:,|$)',headers.get('cache-control',''))
                self.keys,self.fetched_at,self.keys_until=parsed,stamp,stamp+min(3600,int(ttl[1]) if ttl else 300)
            if kid not in self.keys:raise ValueError
            return self.keys[kid]

    async def identity(self,code,transaction):
        try:
            if not isinstance(code,str) or not 1<=len(code)<=4096 or any(ord(c)<33 or ord(c)>126 for c in code):raise ValueError
            async with asyncio.timeout(TOTAL_TIMEOUT),httpx.AsyncClient(transport=self.transport,timeout=httpx.Timeout(10,connect=5),follow_redirects=False,trust_env=False) as client:
                body,_=await response_json(client,'POST',TOKEN_URL,data={'client_id':self.config.client_id,'client_secret':self.config.client_secret,'code':code,'code_verifier':transaction['verifier'],'grant_type':'authorization_code','redirect_uri':self.config.callback})
                token=body.get('id_token')
                if not isinstance(token,str) or len(token)>16384 or len(token.split('.'))!=3:raise ValueError
                # Enforce strict JSON before the JWT library validates the signature.
                for section in token.split('.')[:2]:
                    object_json(base64.urlsafe_b64decode(section+'='*(-len(section)%4)).decode('utf-8'))
                header=jwt.get_unverified_header(token)
                if header.get('alg')!='RS256' or header.get('crit') or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',header.get('kid','')):raise ValueError
                key=await self.signing_key(client,header['kid'])
                claims=jwt.decode(token,key,algorithms=['RS256'],audience=self.config.client_id,issuer=['https://accounts.google.com','accounts.google.com'],leeway=30,options={'require':['iss','aud','sub','iat','exp','nonce','email','email_verified'],'strict_aud':True})
            if type(claims['iat']) is not int or type(claims['exp']) is not int or claims['iat']<transaction['created_at']-60 or claims['email_verified'] is not True:raise ValueError
            if not isinstance(claims['nonce'],str) or len(claims['nonce'])>128 or not secrets.compare_digest(digest(claims['nonce']),transaction['nonce_hash']):raise ValueError
            if not isinstance(claims['sub'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}',claims['sub']):raise ValueError
            if claims.get('azp',self.config.client_id)!=self.config.client_id:raise ValueError
            email=email_address(claims['email'])
            hosted=claims.get('hd')
            authoritative=email.endswith('@gmail.com') or isinstance(hosted,str) and bool(re.fullmatch(r'[a-zA-Z0-9.-]{1,253}',hosted))
            return {'sub':claims['sub'],'email':email,'authoritative':authoritative}
        except GoogleError:
            raise
        except (httpx.HTTPError,TimeoutError,ValueError,TypeError,KeyError,UnicodeError,RecursionError,jwt.PyJWTError):
            raise GoogleError('Google could not verify this sign-in. Start again or use your password.') from None
