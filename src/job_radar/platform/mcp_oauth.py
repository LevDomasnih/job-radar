"""OAuth 2.1 authorization server for remote MCP (ADR 0133).

Clients, pending authorization requests, grants, codes and tokens live in SQLite.
Codes and tokens are stored only as SHA-256 digests; confidential client secrets are
derived from the master key and never stored. Grants are owner-scoped and every token
use re-checks that the grant still exists and the account is active and approved.
"""
from dataclasses import asdict, dataclass
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import time
from urllib.parse import urlsplit

import anyio
from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError, RefreshToken,
    RegistrationError, TokenError, construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from job_radar.platform.security import digest
from job_radar.platform.store import Store
from job_radar.storage.repository import now

SCOPES = ('read', 'write', 'run')
ELEVATED_SCOPES = ('write', 'run')
REQUEST_TTL = 600
CODE_TTL = 300
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
ROTATED_REFRESH_RETENTION = 7 * 86400
UNGRANTED_CLIENT_TTL = 3600
UNGRANTED_EVICT_AGE = 900
MAX_UNGRANTED_CLIENTS = 1000
MAX_PENDING_REQUESTS = 2000
MAX_GRANTS_PER_USER = 25
MAX_STATE_LENGTH = 512
MAX_REDIRECT_URIS = 5
MAX_REDIRECT_URI = 2048
MAX_CLIENT_NAME = 100
TOUCH_INTERVAL = 300
EVENT_RETENTION = 30 * 86400
RECENT_EVENTS = 5
REGISTRATION_SETTING = 'mcp_oauth_registration'
CONFIG_SETTING = 'mcp_oauth_config'
ENDPOINT_MODES = ('active', 'read_only', 'paused')
# (field_name, env_var, default, min_value, max_value)
INT_CONFIG_SPECS = (
    ('max_concurrent', 'JOB_RADAR_MCP_MAX_CONCURRENT', 12, 1, 32),
    ('max_per_user', 'JOB_RADAR_MCP_MAX_PER_USER', 3, 1, 8),
    ('max_queued_per_user', 'JOB_RADAR_MCP_MAX_QUEUED_PER_USER', 8, 0, 32),
    ('max_queued_total', 'JOB_RADAR_MCP_MAX_QUEUED_TOTAL', 128, 0, 512),
    ('grant_rpm', 'JOB_RADAR_MCP_GRANT_RPM', 120, 10, 600),
    ('user_rpm', 'JOB_RADAR_MCP_USER_RPM', 180, 10, 1000),
    ('ip_rpm', 'JOB_RADAR_MCP_IP_RPM', 3600, 60, 20000),
    ('global_rpm', 'JOB_RADAR_MCP_GLOBAL_RPM', 4000, 100, 20000),
    ('writes_per_10m', 'JOB_RADAR_MCP_WRITES_PER_10M', 30, 1, 120),
    ('writes_per_24h', 'JOB_RADAR_MCP_WRITES_PER_24H', 120, 1, 1000),
    ('user_writes_per_10m', 'JOB_RADAR_MCP_USER_WRITES_PER_10M', 60, 1, 240),
    ('user_writes_per_24h', 'JOB_RADAR_MCP_USER_WRITES_PER_24H', 240, 1, 2000),
    ('global_writes_per_10m', 'JOB_RADAR_MCP_GLOBAL_WRITES_PER_10M', 600, 10, 5000),
    ('runs_per_10m', 'JOB_RADAR_MCP_RUNS_PER_10M', 1, 1, 10),
    ('runs_per_24h', 'JOB_RADAR_MCP_RUNS_PER_24H', 6, 1, 24),
    ('user_runs_per_10m', 'JOB_RADAR_MCP_USER_RUNS_PER_10M', 2, 1, 20),
    ('user_runs_per_24h', 'JOB_RADAR_MCP_USER_RUNS_PER_24H', 10, 1, 48),
    ('max_grants_per_user', 'JOB_RADAR_MCP_MAX_GRANTS_PER_USER', MAX_GRANTS_PER_USER, 1, 50),
)
INT_CONFIG_MAP = {name: (env_var, default, low, high) for name, env_var, default, low, high in INT_CONFIG_SPECS}
LOOPBACK_HOSTS = frozenset({'127.0.0.1', '::1', 'localhost'})
DNS_HOST = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$')
CODE_CHALLENGE_RE = re.compile(r'^[A-Za-z0-9_-]{43,128}$')
AUTH_METHODS = frozenset({'none', 'client_secret_post', 'client_secret_basic'})
REDIRECT_RULE = ('Redirect URIs must be exact public https:// URIs or loopback http://127.0.0.1, http://[::1] '
                 'or http://localhost URIs, without fragments or credentials.')


class GrantCode(AuthorizationCode):
    grant_id: int


class GrantRefreshToken(RefreshToken):
    grant_id: int


class GrantAccessToken(AccessToken):
    grant_id: int


class ConsentError(ValueError):
    """The pending authorization request is unknown, expired or already used."""


@dataclass(frozen=True)
class MCPConfig:
    endpoint_mode: str = 'active'
    registration_open: bool = True
    max_concurrent: int = 12
    max_per_user: int = 3
    max_queued_per_user: int = 8
    max_queued_total: int = 128
    grant_rpm: int = 120
    user_rpm: int = 180
    ip_rpm: int = 3600
    global_rpm: int = 4000
    writes_per_10m: int = 30
    writes_per_24h: int = 120
    user_writes_per_10m: int = 60
    user_writes_per_24h: int = 240
    global_writes_per_10m: int = 600
    runs_per_10m: int = 1
    runs_per_24h: int = 6
    user_runs_per_10m: int = 2
    user_runs_per_24h: int = 10
    max_grants_per_user: int = MAX_GRANTS_PER_USER
    overridden: bool = False


def enabled():
    return os.getenv('JOB_RADAR_REMOTE_MCP', 'false').strip().lower() == 'true'


def _parse_bool_env(name, default):
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    low = raw.strip().lower()
    if low in {'true', '1', 'yes'}:
        return True
    if low in {'false', '0', 'no'}:
        return False
    return default


def _parse_int(raw, default, low, high):
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def env_defaults():
    """Server defaults parsed from JOB_RADAR_MCP_* environment variables (clamped to safe bounds)."""
    mode_raw = os.getenv('JOB_RADAR_MCP_ENDPOINT_MODE', 'active').strip().lower()
    mode = mode_raw if mode_raw in ENDPOINT_MODES else 'active'
    reg_open = _parse_bool_env('JOB_RADAR_MCP_REGISTRATION_OPEN', True)
    values = {}
    for name, env_var, default, low, high in INT_CONFIG_SPECS:
        fallback = MAX_GRANTS_PER_USER if name == 'max_grants_per_user' else default
        raw = os.getenv(env_var)
        values[name] = _parse_int(raw, fallback, low, high) if raw is not None and raw.strip() else max(low, min(high, fallback))
    values['max_per_user'] = min(values['max_per_user'], values['max_concurrent'])
    return MCPConfig(endpoint_mode=mode, registration_open=reg_open, overridden=False, **values)


def registration_open(store):
    row = store.db.execute('SELECT value FROM app_settings WHERE key=?', (REGISTRATION_SETTING,)).fetchone()
    if row is None:
        return _parse_bool_env('JOB_RADAR_MCP_REGISTRATION_OPEN', True)
    return row['value'] != '0'


def set_registration_open(store, value):
    store.db.execute('INSERT INTO app_settings (key,value,updated_at) VALUES (?,?,?) '
                     'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                     (REGISTRATION_SETTING, '1' if value else '0', now()))


def load_config(store):
    """Effective Remote MCP config: .env server defaults overlaid with any admin app_settings overrides."""
    base = asdict(env_defaults())
    base.pop('overridden', None)
    overridden = False
    reg_row = store.db.execute('SELECT value FROM app_settings WHERE key=?', (REGISTRATION_SETTING,)).fetchone()
    if reg_row is not None:
        base['registration_open'] = reg_row['value'] != '0'
        overridden = True
    cfg_row = store.db.execute('SELECT value FROM app_settings WHERE key=?', (CONFIG_SETTING,)).fetchone()
    if cfg_row is not None:
        try:
            saved = json.loads(cfg_row['value'])
        except (TypeError, ValueError):
            saved = {}
        if isinstance(saved, dict):
            if saved.get('endpoint_mode') in ENDPOINT_MODES:
                base['endpoint_mode'] = saved['endpoint_mode']
                overridden = True
            for name, (_, default, low, high) in INT_CONFIG_MAP.items():
                if name in saved:
                    base[name] = _parse_int(saved[name], base[name], low, high)
                    overridden = True
    base['max_per_user'] = min(base['max_per_user'], base['max_concurrent'])
    return MCPConfig(overridden=overridden, **base)


def validate_config_updates(data):
    """Parse and validate admin form fields for Remote MCP config; raises ValueError on invalid input."""
    updates = {}
    if 'endpoint_mode' in data:
        mode = str(data.get('endpoint_mode', '')).strip()
        if mode not in ENDPOINT_MODES:
            raise ValueError('Choose a valid Remote MCP endpoint mode.')
        updates['endpoint_mode'] = mode
    for name, (_, _, low, high) in INT_CONFIG_MAP.items():
        if name not in data:
            continue
        raw = str(data.get(name, '')).strip()
        if not raw.isascii() or not raw.isdigit():
            raise ValueError(f'{name.replace("_", " ").capitalize()} must be a whole number between {low} and {high}.')
        val = int(raw)
        if not (low <= val <= high):
            raise ValueError(f'{name.replace("_", " ").capitalize()} must be between {low} and {high}.')
        updates[name] = val
    if 'max_per_user' in updates and 'max_concurrent' in updates and updates['max_per_user'] > updates['max_concurrent']:
        raise ValueError('Per-user concurrency burst cannot exceed global max concurrent calls.')
    return updates


def save_config(store, updates):
    """Caller holds the write transaction. Persists validated overrides into app_settings."""
    current = {}
    row = store.db.execute('SELECT value FROM app_settings WHERE key=?', (CONFIG_SETTING,)).fetchone()
    if row is not None:
        try:
            parsed = json.loads(row['value'])
            if isinstance(parsed, dict):
                current = parsed
        except (TypeError, ValueError):
            current = {}
    if 'registration_open' in updates:
        set_registration_open(store, bool(updates['registration_open']))
    for key, val in updates.items():
        if key == 'endpoint_mode' and val in ENDPOINT_MODES:
            current['endpoint_mode'] = val
        elif key in INT_CONFIG_MAP:
            _, _, low, high = INT_CONFIG_MAP[key]
            current[key] = _parse_int(val, low, low, high)
    store.db.execute(
        'INSERT INTO app_settings (key,value,updated_at) VALUES (?,?,?) '
        'ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
        (CONFIG_SETTING, json.dumps(current, sort_keys=True), now()),
    )
    return load_config(store)


def reset_config(store):
    """Caller holds the write transaction. Clears dashboard overrides so server .env defaults apply."""
    store.db.execute('DELETE FROM app_settings WHERE key IN (?,?)', (CONFIG_SETTING, REGISTRATION_SETTING))
    return load_config(store)


def admin_summary(store, queue=None, stamp=None):
    """Aggregate-only operational metrics for /admin?view=mcp (zero private user data)."""
    stamp = time.time() if stamp is None else stamp
    active_grants = store.db.execute('SELECT count(*) FROM mcp_oauth_grants').fetchone()[0]
    connected_users = store.db.execute('SELECT count(DISTINCT user_id) FROM mcp_oauth_grants').fetchone()[0]
    granted_clients = store.db.execute(
        'SELECT count(*) FROM mcp_oauth_clients c WHERE EXISTS (SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=c.client_id)'
    ).fetchone()[0]
    ungranted_clients = store.db.execute(
        'SELECT count(*) FROM mcp_oauth_clients c WHERE NOT EXISTS (SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=c.client_id)'
    ).fetchone()[0]
    outcomes = {r['outcome']: r['c'] for r in store.db.execute(
        'SELECT outcome,count(*) AS c FROM mcp_oauth_grant_events WHERE created_at>=? GROUP BY outcome', (stamp - 86400,)
    )}
    return {
        'active_grants': active_grants,
        'connected_users': connected_users,
        'granted_clients': granted_clients,
        'ungranted_clients': ungranted_clients,
        'events_24h_ok': outcomes.get('ok', 0),
        'events_24h_rejected': outcomes.get('rejected', 0),
        'events_24h_limited': outcomes.get('limited', 0),
        'queue': queue.stats() if queue is not None else {'active': 0, 'max_concurrent': 0, 'queued': 0, 'max_queued_total': 0, 'active_users': 0},
    }


def redirect_uri_allowed(uri):
    if not isinstance(uri, str) or len(uri) > MAX_REDIRECT_URI or any(ord(c) <= 32 or ord(c) == 127 for c in uri):
        return False
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or '').lower()
    if (port is not None and port == 0) or '#' in uri or parts.username is not None or parts.password is not None or '@' in parts.netloc or not host:
        return False
    if parts.scheme == 'http':
        return host in LOOPBACK_HOSTS
    if parts.scheme != 'https':
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return len(host) <= 253 and host != 'localhost' and not host.endswith('.localhost') and bool(DNS_HOST.fullmatch(host))


def redirect_origin(uri):
    parts = urlsplit(uri)
    host = (parts.hostname or '').lower()
    if ':' in host:
        host = f'[{host}]'
    port = f':{parts.port}' if parts.port is not None else ''
    return f'{parts.scheme}://{host}{port}'


def _clean_name(value):
    name = ' '.join(str(value or '').split())
    if len(name) > MAX_CLIENT_NAME or any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 or 0x200b <= ord(c) <= 0x200f
                                          or 0x202a <= ord(c) <= 0x202e or 0x2066 <= ord(c) <= 0x2069 for c in name):
        raise RegistrationError('invalid_client_metadata', f'client_name must be one line of at most {MAX_CLIENT_NAME} characters.')
    return name


# Clients -----------------------------------------------------------------

def register_client(store, vault, client_info, stamp=None):
    stamp = time.time() if stamp is None else stamp
    if not registration_open(store):
        raise RegistrationError('invalid_client_metadata', 'Client registration is currently disabled on this server.')
    uris = [str(uri) for uri in client_info.redirect_uris or ()]
    if not uris or len(uris) > MAX_REDIRECT_URIS or not all(redirect_uri_allowed(uri) for uri in uris):
        raise RegistrationError('invalid_redirect_uri', REDIRECT_RULE)
    if client_info.token_endpoint_auth_method not in AUTH_METHODS:
        raise RegistrationError('invalid_client_metadata', 'Unsupported token_endpoint_auth_method.')
    client_info.client_name = _clean_name(client_info.client_name) or None
    full = False
    with store.transaction():
        prune_clients(store, stamp)
        pending = store.db.execute('SELECT count(*) FROM mcp_oauth_clients c WHERE NOT EXISTS '
                                   '(SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=c.client_id)').fetchone()[0]
        if pending >= MAX_UNGRANTED_CLIENTS:
            overflow = pending - MAX_UNGRANTED_CLIENTS + 1
            store.db.execute('DELETE FROM mcp_oauth_clients WHERE client_id IN ('
                             'SELECT c.client_id FROM mcp_oauth_clients c WHERE c.created_at<? AND NOT EXISTS '
                             '(SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=c.client_id) '
                             'ORDER BY c.created_at ASC LIMIT ?)', (stamp - UNGRANTED_EVICT_AGE, overflow))
            pending = store.db.execute('SELECT count(*) FROM mcp_oauth_clients c WHERE NOT EXISTS '
                                       '(SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=c.client_id)').fetchone()[0]
        if pending >= MAX_UNGRANTED_CLIENTS:
            full = True
        else:
            confidential = client_info.token_endpoint_auth_method != 'none'
            # The SDK echoes this object to the client after registration; the secret is derivable, so nothing secret is stored.
            client_info.client_secret = vault.oauth_client_secret(client_info.client_id) if confidential else None
            client_info.client_secret_expires_at = 0 if confidential else None
            metadata = client_info.model_dump(mode='json', exclude={'client_secret'})
            store.db.execute('INSERT INTO mcp_oauth_clients (client_id,metadata_json,confidential,created_at) VALUES (?,?,?,?)',
                             (client_info.client_id, json.dumps(metadata), int(confidential), stamp))
    if full:
        raise RegistrationError('invalid_client_metadata', 'Client registration is temporarily unavailable.')


def get_client(store, vault, client_id):
    row = store.db.execute('SELECT metadata_json,confidential FROM mcp_oauth_clients WHERE client_id=?', (str(client_id)[:100],)).fetchone()
    if not row:
        return None
    data = json.loads(row['metadata_json'])
    if row['confidential']:
        data['client_secret'] = vault.oauth_client_secret(data['client_id'])
    return OAuthClientInformationFull.model_validate(data)


def prune_clients(store, stamp):
    store.db.execute('DELETE FROM mcp_oauth_clients WHERE created_at<? AND NOT EXISTS '
                     '(SELECT 1 FROM mcp_oauth_grants g WHERE g.client_id=mcp_oauth_clients.client_id)',
                     (stamp - UNGRANTED_CLIENT_TTL,))


# Authorization requests and consent -----------------------------------------

def create_request(store, client, params, resource, stamp=None):
    stamp = time.time() if stamp is None else stamp
    if params.resource is not None and params.resource.rstrip('/') != resource:
        raise AuthorizeError('invalid_target', 'This server only issues tokens for its own MCP endpoint.')
    if params.state is not None and len(params.state) > MAX_STATE_LENGTH:
        raise AuthorizeError('invalid_request', f'state must be at most {MAX_STATE_LENGTH} characters.')
    if not CODE_CHALLENGE_RE.fullmatch(str(params.code_challenge or '')):
        raise AuthorizeError('invalid_request', 'Invalid PKCE code_challenge.')
    requested = [scope for scope in SCOPES if scope in set(params.scopes or SCOPES)]
    token = secrets.token_urlsafe(32)
    payload = {'state': params.state, 'scopes': requested, 'code_challenge': params.code_challenge,
               'redirect_uri': str(params.redirect_uri),
               'redirect_uri_provided_explicitly': params.redirect_uri_provided_explicitly, 'resource': resource}
    full = False
    with store.transaction():
        store.db.execute('DELETE FROM mcp_oauth_requests WHERE expires_at<?', (stamp,))
        if store.db.execute('SELECT count(*) FROM mcp_oauth_requests').fetchone()[0] >= MAX_PENDING_REQUESTS:
            full = True
        else:
            store.db.execute('INSERT INTO mcp_oauth_requests (id_hash,client_id,params_json,created_at,expires_at) VALUES (?,?,?,?,?)',
                             (digest(token), client.client_id, json.dumps(payload), stamp, stamp + REQUEST_TTL))
    if full:
        raise AuthorizeError('temporarily_unavailable', 'Authorization is temporarily unavailable; try again shortly.')
    return token


def pending_request(store, token, stamp=None):
    """Consent-screen view of a pending request; never returns secrets or the PKCE challenge."""
    stamp = time.time() if stamp is None else stamp
    if not isinstance(token, str) or not 20 <= len(token) <= 100:
        return None
    row = store.db.execute('SELECT r.params_json,c.metadata_json FROM mcp_oauth_requests r '
                           'JOIN mcp_oauth_clients c ON c.client_id=r.client_id WHERE r.id_hash=? AND r.expires_at>=?',
                           (digest(token), stamp)).fetchone()
    if not row:
        return None
    params, client = json.loads(row['params_json']), json.loads(row['metadata_json'])
    return {'client_name': client.get('client_name') or '', 'redirect_origin': redirect_origin(params['redirect_uri']),
            'redirect_host': urlsplit(params['redirect_uri']).netloc, 'scopes': params['scopes'],
            'elevated': [scope for scope in params['scopes'] if scope in ELEVATED_SCOPES]}


def _take_request(store, token, stamp):
    row = store.db.execute('SELECT client_id,params_json FROM mcp_oauth_requests WHERE id_hash=? AND expires_at>=?',
                           (digest(str(token)), stamp)).fetchone()
    if not row:
        raise ConsentError('This authorization request expired. Start the connection again from your assistant.')
    store.db.execute('DELETE FROM mcp_oauth_requests WHERE id_hash=?', (digest(str(token)),))
    return row['client_id'], json.loads(row['params_json'])


def approve(store, user_id, token, granted, stamp=None):
    """Create or replace the user's grant and return the redirect carrying a fresh code."""
    stamp = time.time() if stamp is None else stamp
    with store.transaction():
        client_id, params = _take_request(store, token, stamp)
        scopes = ['read'] + [scope for scope in ELEVATED_SCOPES if scope in params['scopes'] and scope in set(granted)]
        existing = store.db.execute('SELECT id,scopes FROM mcp_oauth_grants WHERE user_id=? AND client_id=?', (user_id, client_id)).fetchone()
        if existing:
            grant_id = existing['id']
            if existing['scopes'] != ' '.join(scopes):
                store.db.execute('DELETE FROM mcp_oauth_tokens WHERE grant_id=?', (grant_id,))  # Changed consent invalidates old tokens.
            store.db.execute('UPDATE mcp_oauth_grants SET scopes=?,updated_at=? WHERE id=?', (' '.join(scopes), stamp, grant_id))
        else:
            max_grants = load_config(store).max_grants_per_user
            if store.db.execute('SELECT count(*) FROM mcp_oauth_grants WHERE user_id=?', (user_id,)).fetchone()[0] >= max_grants:
                raise ConsentError(f'You can connect at most {max_grants} assistants. Revoke an unused connection under Account → Connected apps first.')
            grant_id = store.db.execute('INSERT INTO mcp_oauth_grants (user_id,client_id,scopes,created_at,updated_at) VALUES (?,?,?,?,?)',
                                        (user_id, client_id, ' '.join(scopes), stamp, stamp)).lastrowid
        code = secrets.token_urlsafe(32)
        store.db.execute('INSERT INTO mcp_oauth_codes VALUES (?,?,?,?,?,?,?,?,?)',
                         (digest(code), grant_id, client_id, ' '.join(scopes), params['code_challenge'], params['redirect_uri'],
                          int(params['redirect_uri_provided_explicitly']), params['resource'], stamp + CODE_TTL))
    return construct_redirect_uri(params['redirect_uri'], code=code, state=params['state'])


def deny(store, token, stamp=None):
    stamp = time.time() if stamp is None else stamp
    with store.transaction():
        _, params = _take_request(store, token, stamp)
    return construct_redirect_uri(params['redirect_uri'], error='access_denied', state=params['state'])


# Codes and tokens -------------------------------------------------------------

def load_code(store, client, code):
    row = store.db.execute('SELECT c.*,g.user_id FROM mcp_oauth_codes c JOIN mcp_oauth_grants g ON g.id=c.grant_id '
                           'WHERE c.code_hash=? AND c.client_id=?', (digest(str(code)), client.client_id)).fetchone()
    if not row:
        return None
    return GrantCode(code=code, scopes=row['scopes'].split(), expires_at=row['expires_at'], client_id=row['client_id'],
                     code_challenge=row['code_challenge'], redirect_uri=row['redirect_uri'],
                     redirect_uri_provided_explicitly=bool(row['redirect_uri_provided_explicitly']),
                     resource=row['resource'], subject=row['user_id'], grant_id=row['grant_id'])


def _active_grant(store, grant_id):
    return store.db.execute("SELECT g.* FROM mcp_oauth_grants g JOIN users u ON u.id=g.user_id "
                            "WHERE g.id=? AND u.active=1 AND u.approval_status='approved'", (grant_id,)).fetchone()


def _issue(store, grant_id, scopes, resource, stamp):
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    store.db.executemany('INSERT INTO mcp_oauth_tokens (token_hash,grant_id,kind,scopes,resource,created_at,expires_at) VALUES (?,?,?,?,?,?,?)',
                         [(digest(access), grant_id, 'access', ' '.join(scopes), resource, stamp, stamp + ACCESS_TTL),
                          (digest(refresh), grant_id, 'refresh', ' '.join(scopes), resource, stamp, stamp + REFRESH_TTL)])
    return OAuthToken(access_token=access, token_type='Bearer', expires_in=ACCESS_TTL, refresh_token=refresh, scope=' '.join(scopes))


def exchange_code(store, client, code, stamp=None):
    stamp = time.time() if stamp is None else stamp
    issued = None
    with store.transaction():
        grant = _active_grant(store, code.grant_id)
        if grant:
            used = store.db.execute('DELETE FROM mcp_oauth_codes WHERE code_hash=? AND client_id=? AND expires_at>=?',
                                    (digest(code.code), client.client_id, stamp)).rowcount
            if used == 1:
                scopes = [scope for scope in code.scopes if scope in grant['scopes'].split()]
                issued = _issue(store, grant['id'], scopes, code.resource, stamp)
    if issued is None:
        raise TokenError('invalid_grant', 'Authorization code is invalid or already used.')
    return issued


def load_refresh(store, client, token, stamp=None):
    stamp = time.time() if stamp is None else stamp
    row = store.db.execute("SELECT t.*,g.user_id,g.client_id FROM mcp_oauth_tokens t JOIN mcp_oauth_grants g ON g.id=t.grant_id "
                           "WHERE t.token_hash=? AND t.kind='refresh'", (digest(str(token)),)).fetchone()
    if not row or row['client_id'] != client.client_id:
        return None
    if row['rotated_at'] is not None:
        with store.transaction():  # Refresh-token reuse: assume theft and revoke the whole grant.
            store.db.execute('DELETE FROM mcp_oauth_grants WHERE id=?', (row['grant_id'],))
        return None
    if row['expires_at'] < stamp:
        return None
    return GrantRefreshToken(token=token, client_id=row['client_id'], scopes=row['scopes'].split(), expires_at=int(row['expires_at']),
                             resource=row['resource'], subject=row['user_id'], grant_id=row['grant_id'])


def exchange_refresh(store, client, refresh, scopes, stamp=None):
    stamp = time.time() if stamp is None else stamp
    issued = None
    with store.transaction():
        grant = _active_grant(store, refresh.grant_id)
        if grant and grant['client_id'] == client.client_id:
            rotated = store.db.execute(
                "UPDATE mcp_oauth_tokens SET rotated_at=? WHERE token_hash=? AND kind='refresh' AND rotated_at IS NULL AND expires_at>=?",
                (stamp, digest(refresh.token), stamp),
            ).rowcount
            if rotated == 1:
                store.db.execute("DELETE FROM mcp_oauth_tokens WHERE grant_id=? AND kind='access' AND expires_at<?", (grant['id'], stamp))
                allowed = set(grant['scopes'].split()) & set(refresh.scopes)
                issued = _issue(store, grant['id'], [scope for scope in SCOPES if scope in allowed and scope in set(scopes)], refresh.resource, stamp)
    if issued is None:
        raise TokenError('invalid_grant', 'Refresh token is invalid or already used.')
    return issued


def load_access(store, token, stamp=None):
    stamp = time.time() if stamp is None else stamp
    row = store.db.execute("SELECT t.*,g.user_id,g.client_id,g.last_used_at FROM mcp_oauth_tokens t "
                           "JOIN mcp_oauth_grants g ON g.id=t.grant_id JOIN users u ON u.id=g.user_id "
                           "WHERE t.token_hash=? AND t.kind='access' AND t.expires_at>=? AND u.active=1 AND u.approval_status='approved'",
                           (digest(str(token)), stamp)).fetchone()
    if not row:
        return None
    if row['last_used_at'] is None or stamp - row['last_used_at'] >= TOUCH_INTERVAL:
        with store.transaction():
            store.db.execute('UPDATE mcp_oauth_grants SET last_used_at=? WHERE id=?', (stamp, row['grant_id']))
    return GrantAccessToken(token=token, client_id=row['client_id'], scopes=row['scopes'].split(), expires_at=int(row['expires_at']),
                            resource=row['resource'], subject=row['user_id'], grant_id=row['grant_id'])


def lookup_access_grant(store, token, stamp=None):
    """Read-only lookup for HTTP rate limiting: returns (grant_id, user_id) for a live access token, or None."""
    stamp = time.time() if stamp is None else stamp
    row = store.db.execute("SELECT g.id,g.user_id FROM mcp_oauth_tokens t "
                           "JOIN mcp_oauth_grants g ON g.id=t.grant_id JOIN users u ON u.id=g.user_id "
                           "WHERE t.token_hash=? AND t.kind='access' AND t.expires_at>=? AND u.active=1 AND u.approval_status='approved'",
                           (digest(str(token)), stamp)).fetchone()
    return (row['id'], row['user_id']) if row else None


def _touch_last_used(db_path, grant_id, stamp):
    """Best-effort short-timeout update of last_used_at; never fails an authenticated request."""
    try:
        with Store(db_path) as store:
            store.db.execute('PRAGMA busy_timeout=500')
            with store.transaction():
                store.db.execute('UPDATE mcp_oauth_grants SET last_used_at=? WHERE id=?', (stamp, grant_id))
    except sqlite3.Error:
        pass


def verify_access_token(db_path, token, stamp=None):
    """Verify an access token read-only; best-effort write touch when last_used_at is stale."""
    stamp = time.time() if stamp is None else stamp
    with Store(db_path, readonly=True) as store:
        row = store.db.execute("SELECT t.*,g.user_id,g.client_id,g.last_used_at FROM mcp_oauth_tokens t "
                               "JOIN mcp_oauth_grants g ON g.id=t.grant_id JOIN users u ON u.id=g.user_id "
                               "WHERE t.token_hash=? AND t.kind='access' AND t.expires_at>=? AND u.active=1 AND u.approval_status='approved'",
                               (digest(str(token)), stamp)).fetchone()
    if not row:
        return None
    if row['last_used_at'] is None or stamp - row['last_used_at'] >= TOUCH_INTERVAL:
        _touch_last_used(db_path, row['grant_id'], stamp)
    return GrantAccessToken(token=token, client_id=row['client_id'], scopes=row['scopes'].split(), expires_at=int(row['expires_at']),
                            resource=row['resource'], subject=row['user_id'], grant_id=row['grant_id'])


def revoke(store, token):
    with store.transaction():
        if isinstance(token, GrantRefreshToken):
            store.db.execute('DELETE FROM mcp_oauth_tokens WHERE grant_id=?', (token.grant_id,))
        else:
            store.db.execute('DELETE FROM mcp_oauth_tokens WHERE token_hash=?', (digest(token.token),))


# Owner views and lifecycle -----------------------------------------------------

def grants(store, user_id):
    rows = store.db.execute('SELECT g.id,g.scopes,g.created_at,g.last_used_at,c.metadata_json FROM mcp_oauth_grants g '
                            'JOIN mcp_oauth_clients c ON c.client_id=g.client_id WHERE g.user_id=? '
                            'ORDER BY COALESCE(g.last_used_at,g.created_at) DESC,g.id DESC', (user_id,)).fetchall()
    events_by_grant = {}
    if rows:
        for event in store.db.execute(
            'SELECT grant_id,tool,target,outcome,created_at FROM ('
            'SELECT e.grant_id,e.tool,e.target,e.outcome,e.created_at,'
            'ROW_NUMBER() OVER (PARTITION BY e.grant_id ORDER BY e.created_at DESC,e.id DESC) AS rn '
            'FROM mcp_oauth_grant_events e JOIN mcp_oauth_grants g ON g.id=e.grant_id WHERE g.user_id=?'
            ') WHERE rn<=? ORDER BY grant_id,rn', (user_id, RECENT_EVENTS),
        ):
            events_by_grant.setdefault(event['grant_id'], []).append(
                {'tool': event['tool'], 'target': event['target'], 'outcome': event['outcome'], 'created_at': event['created_at']})
    return [{'id': row['id'], 'scopes': row['scopes'].split(), 'created_at': row['created_at'], 'last_used_at': row['last_used_at'],
             'client_name': json.loads(row['metadata_json']).get('client_name') or '', 'events': events_by_grant.get(row['id'], [])} for row in rows]


def record_event(store, grant_id, tool, target, outcome, stamp=None):
    """Caller holds the write transaction. Content-free: tool name, target ids and outcome only."""
    store.db.execute('INSERT INTO mcp_oauth_grant_events (grant_id,tool,target,outcome,created_at) '
                     'SELECT ?,?,?,?,? WHERE EXISTS (SELECT 1 FROM mcp_oauth_grants WHERE id=?)',
                     (grant_id, tool, target[:80], outcome, time.time() if stamp is None else stamp, grant_id))


def recent_count(store, grant_id, tools, since):
    marks = ','.join('?' * len(tools))
    return store.db.execute(f"SELECT count(*) FROM mcp_oauth_grant_events WHERE grant_id=? AND outcome='ok' AND tool IN ({marks}) AND created_at>=?",
                            (grant_id, *tools, since)).fetchone()[0]


def recent_user_count(store, user_id, tools, since):
    marks = ','.join('?' * len(tools))
    return store.db.execute(
        f"SELECT count(*) FROM mcp_oauth_grant_events e JOIN mcp_oauth_grants g ON g.id=e.grant_id "
        f"WHERE g.user_id=? AND e.outcome='ok' AND e.tool IN ({marks}) AND e.created_at>=?",
        (user_id, *tools, since),
    ).fetchone()[0]


def recent_global_count(store, tools, since):
    marks = ','.join('?' * len(tools))
    return store.db.execute(
        f"SELECT count(*) FROM mcp_oauth_grant_events WHERE outcome='ok' AND tool IN ({marks}) AND created_at>=?",
        (*tools, since),
    ).fetchone()[0]


def recent_outcome_count(store, grant_id, outcome, since):
    return store.db.execute('SELECT count(*) FROM mcp_oauth_grant_events WHERE grant_id=? AND outcome=? AND created_at>=?',
                            (grant_id, outcome, since)).fetchone()[0]


def revoke_grant(store, user_id, grant_id):
    """Caller holds the write transaction. Returns whether an owned grant was removed."""
    return store.db.execute('DELETE FROM mcp_oauth_grants WHERE id=? AND user_id=?', (grant_id, user_id)).rowcount == 1


def revoke_user(store, user_id):
    """Caller holds the write transaction (password change/reset, disabling, erasure)."""
    store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?', (user_id,))


def prune(store, stamp=None):
    stamp = time.time() if stamp is None else stamp
    with store.transaction():
        store.db.execute('DELETE FROM mcp_oauth_requests WHERE expires_at<?', (stamp,))
        store.db.execute('DELETE FROM mcp_oauth_codes WHERE expires_at<?', (stamp,))
        store.db.execute('DELETE FROM mcp_oauth_tokens WHERE expires_at<? OR (rotated_at IS NOT NULL AND rotated_at<?)',
                         (stamp, stamp - ROTATED_REFRESH_RETENTION))
        store.db.execute('DELETE FROM mcp_oauth_grant_events WHERE created_at<?', (stamp - EVENT_RETENTION,))
        prune_clients(store, stamp)


# SDK provider ------------------------------------------------------------------

class Provider:
    """`OAuthAuthorizationServerProvider` for the SDK routes; SQLite work runs off the event loop."""

    def __init__(self, db_path, vault, origin):
        self.db_path, self.vault = db_path, vault
        self.resource = origin.rstrip('/') + '/mcp'
        self.consent_url = origin.rstrip('/') + '/oauth/consent'

    async def _run(self, function, *args):
        def work():
            with Store(self.db_path) as store:
                return function(store, *args)
        return await anyio.to_thread.run_sync(work)

    async def get_client(self, client_id):
        return await self._run(get_client, self.vault, client_id)

    async def register_client(self, client_info):
        await self._run(register_client, self.vault, client_info)

    async def authorize(self, client, params: AuthorizationParams):
        token = await self._run(create_request, client, params, self.resource)
        return construct_redirect_uri(self.consent_url, request=token)

    async def load_authorization_code(self, client, authorization_code):
        return await self._run(load_code, client, authorization_code)

    async def exchange_authorization_code(self, client, authorization_code):
        return await self._run(exchange_code, client, authorization_code)

    async def load_refresh_token(self, client, refresh_token):
        return await self._run(load_refresh, client, refresh_token)

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        return await self._run(exchange_refresh, client, refresh_token, scopes)

    async def load_access_token(self, token):
        return await anyio.to_thread.run_sync(verify_access_token, self.db_path, token)

    async def revoke_token(self, token):
        await self._run(revoke, token)
