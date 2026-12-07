"""Remote MCP: /oauth authorization server, consent, Connected apps and the /mcp endpoint (ADR 0133)."""
from contextlib import asynccontextmanager
import time
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from mcp.server.auth.middleware.auth_context import AuthContextMiddleware
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser, BearerAuthBackend, RequireAuthMiddleware
from mcp.server.auth.provider import ProviderTokenVerifier
from mcp.server.auth.routes import build_resource_metadata_url, create_auth_routes, create_protected_resource_routes
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp, StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.authentication import AuthCredentials
from starlette.middleware.authentication import AuthenticationMiddleware
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from pydantic import AnyHttpUrl
from starlette.routing import Route

from job_radar.platform import mcp_oauth, operations
from job_radar.platform.store import Store

ISSUER_PATH = '/oauth'
MCP_PATH = '/mcp'
MAX_MCP_BODY = 256 * 1024
METADATA_PATH = '/.well-known/oauth-authorization-server' + ISSUER_PATH


def authorization_routes(provider, origin):
    """SDK authorization-server routes re-rooted under /oauth (signup keeps /register)."""
    routes = create_auth_routes(
        provider=provider,
        issuer_url=AnyHttpUrl(origin + ISSUER_PATH),
        client_registration_options=ClientRegistrationOptions(
            enabled=True, valid_scopes=list(mcp_oauth.SCOPES), default_scopes=list(mcp_oauth.SCOPES)),
        revocation_options=RevocationOptions(enabled=True),
    )
    rerooted = []
    for route in routes:
        path = METADATA_PATH if route.path == '/.well-known/oauth-authorization-server' else ISSUER_PATH + route.path
        rerooted.append(Route(path, endpoint=route.endpoint, methods=sorted(route.methods or ())))
    return rerooted


class _ScopedBearerAuthBackend(BearerAuthBackend):
    """Reuse the request-scoped GrantAccessToken verified by rate-limit middleware to avoid duplicate SQLite opens."""

    async def authenticate(self, conn):
        auth_header = next((conn.headers.get(k) for k in conn.headers if k.lower() == 'authorization'), None)
        if not auth_header or not auth_header.lower().startswith('bearer '):
            return None
        token = auth_header[7:]
        cached = conn.scope.get('_mcp_access_token')
        if isinstance(cached, mcp_oauth.GrantAccessToken) and cached.token == token:
            if cached.expires_at and cached.expires_at < int(time.time()):
                return None
            if self.resource_server_url and not self._issued_for_this_resource(cached.resource):
                return None
            return AuthCredentials(cached.scopes), AuthenticatedUser(cached)
        return await super().authenticate(conn)


class _EndpointModeGuard:
    """ASGI wrapper enforcing paused mode with HTTP 503 before token verification or queuing."""

    def __init__(self, inner, get_config):
        self.inner = inner
        self.get_config = get_config

    async def __call__(self, scope, receive, send):
        if self.get_config().endpoint_mode == 'paused':
            response = JSONResponse(
                {'error': 'service_unavailable', 'error_description': 'Remote MCP is temporarily paused by an administrator.'},
                status_code=503,
                headers={'Retry-After': '60'},
            )
            await response(scope, receive, send)
            return
        await self.inner(scope, receive, send)


def apply_runtime_config(app, config):
    """Apply server defaults or admin overrides live to rate limits, FairQueue, and endpoint mode."""
    app.state.mcp_config = config
    app.state.rate_limiter.configure_mcp(
        token_limit=config.grant_rpm,
        user_limit=config.user_rpm,
        ip_limit=config.ip_rpm,
        global_limit=config.global_rpm,
    )
    if getattr(app.state, 'mcp_queue', None) is not None:
        app.state.mcp_queue.configure(
            max_concurrent=config.max_concurrent,
            max_per_user=config.max_per_user,
            max_queued_per_user=config.max_queued_per_user,
            max_queued_total=config.max_queued_total,
        )


def mount_mcp(app, provider, origin, db_path, vault):
    """Stateless JSON Streamable HTTP at /mcp behind bearer auth bound to this resource."""
    from job_radar.agent_mcp.remote import FairQueue, create_remote_server
    resource = AnyHttpUrl(origin + MCP_PATH)
    with Store(db_path) as store:
        initial_config = mcp_oauth.load_config(store)
    app.state.mcp_queue = FairQueue(
        max_concurrent=initial_config.max_concurrent,
        max_per_user=initial_config.max_per_user,
        max_queued_per_user=initial_config.max_queued_per_user,
        max_queued_total=initial_config.max_queued_total,
    )
    apply_runtime_config(app, initial_config)
    server = create_remote_server(
        db_path, vault=vault, baselines=app.state.baselines,
        fair_queue=app.state.mcp_queue, get_config=lambda: app.state.mcp_config,
    )
    manager = StreamableHTTPSessionManager(
        app=server, stateless=True, json_response=True, max_request_body_size=MAX_MCP_BODY,
        # TrustedHostMiddleware already validates Host for the whole app.
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    inner = AuthenticationMiddleware(
        AuthContextMiddleware(RequireAuthMiddleware(StreamableHTTPASGIApp(manager), ['read'], build_resource_metadata_url(resource))),
        backend=_ScopedBearerAuthBackend(ProviderTokenVerifier(provider), resource_server_url=resource))
    app.router.routes.append(Route(MCP_PATH, endpoint=_EndpointModeGuard(inner, lambda: app.state.mcp_config)))
    app.router.routes.extend(create_protected_resource_routes(
        resource_url=resource, authorization_servers=[AnyHttpUrl(origin + ISSUER_PATH)], scopes_supported=list(mcp_oauth.SCOPES)))
    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with manager.run(), previous(application) as state:
            yield state
    app.router.lifespan_context = lifespan


def install(app, auth, db_path, forms, read_page, recent_auth, render, vault, origin):
    """Install only when remote MCP is enabled; create_app has already checked HTTPS and Secure cookies."""
    provider = mcp_oauth.Provider(db_path, vault, origin)
    app.router.routes.extend(authorization_routes(provider, origin))
    mount_mcp(app, provider, origin, db_path, vault)

    def consent_page(request, token, *, errors=None, status=200, selected_scopes=()):
        with Store(db_path) as store:
            pending = mcp_oauth.pending_request(store, token)
        if not pending:
            raise HTTPException(400, 'This authorization request expired. Start the connection again from your assistant.')
        # The approval POST redirects to the client's validated redirect URI.
        request.state.form_action_origin = pending['redirect_origin']
        response = render(request, 'oauth_consent.html', pending=pending, request_token=token,
                          selected_scopes=set(selected_scopes),
                          confirm_return='/oauth/consent?' + urlencode({'request': token}), errors=errors or {})
        response.status_code = status
        return response

    @read_page('/oauth/consent')
    def consent(request: Request):
        auth(request)
        return consent_page(request, request.query_params.get('request', ''))

    @app.post('/oauth/consent')
    def decide(request: Request, data=Depends(forms.authenticated_password)):
        user = auth(request)
        token = str(data.get('request', ''))
        with Store(db_path) as store:
            pending = mcp_oauth.pending_request(store, token)
        if not pending:
            raise HTTPException(400, 'This authorization request expired. Start the connection again from your assistant.')
        if data.get('decision') != 'approve':
            with Store(db_path) as store:
                target = mcp_oauth.deny(store, token)
            return RedirectResponse(target, 303)
        granted = [scope for scope in mcp_oauth.ELEVATED_SCOPES if data.get('scope_' + scope) == 'on' and scope in pending['elevated']]
        if granted:
            try:
                recent_auth(request, data)  # Write and run access are high-impact security changes.
            except HTTPException as exc:
                if exc.status_code not in {400, 428, 429}:
                    raise
                request.state.reauth_prompt = exc.status_code == 428
                return consent_page(request, token, errors={'form': str(exc.detail)}, status=exc.status_code, selected_scopes=granted)
        try:
            with Store(db_path) as store:
                target = mcp_oauth.approve(store, user['id'], token, granted)
        except mcp_oauth.ConsentError as exc:
            raise HTTPException(400, str(exc)) from None
        return RedirectResponse(target, 303)

    @app.post('/account/connected-apps/{grant_id}/revoke')
    def revoke_app(request: Request, grant_id: int, data=Depends(forms.authenticated)):
        user = auth(request)
        with Store(db_path) as store, store.transaction():
            if not mcp_oauth.revoke_grant(store, user['id'], grant_id):
                raise HTTPException(404, 'Connected app not found')
        return RedirectResponse('/account#connected-apps', 303)

    @app.post('/admin/mcp-registration')
    def registration_switch(request: Request, data=Depends(forms.authenticated_password)):
        actor = auth(request, admin=True)
        recent_auth(request, data)
        if data.get('open') not in {'1', '0'}:
            raise HTTPException(400, 'Choose whether assistants may register.')
        is_open = data.get('open') == '1'
        with Store(db_path) as store, store.transaction():
            mcp_oauth.set_registration_open(store, is_open)
            operations.event(store, actor['id'], actor['id'], 'mcp_registration_open' if is_open else 'mcp_registration_closed')
            updated = mcp_oauth.load_config(store)
        apply_runtime_config(app, updated)
        return RedirectResponse('/admin?view=mcp&saved=1', 303)

    @app.post('/admin/mcp/config')
    def update_config(request: Request, data=Depends(forms.authenticated_password)):
        actor = auth(request, admin=True)
        recent_auth(request, data)
        action = str(data.get('action', 'save')).strip()
        if action == 'reset':
            with Store(db_path) as store, store.transaction():
                updated = mcp_oauth.reset_config(store)
                operations.event(store, actor['id'], actor['id'], 'mcp_config_reset')
            apply_runtime_config(app, updated)
            return RedirectResponse('/admin?view=mcp&reset=1', 303)
        try:
            updates = mcp_oauth.validate_config_updates(data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        if 'open' in data:
            if data.get('open') not in {'1', '0'}:
                raise HTTPException(400, 'Choose whether assistants may register.')
            updates['registration_open'] = data.get('open') == '1'
        if not updates:
            raise HTTPException(400, 'Choose at least one Remote MCP setting to update.')
        with Store(db_path) as store, store.transaction():
            updated = mcp_oauth.save_config(store, updates)
            audit_action = f"mcp_mode_{updates['endpoint_mode']}" if 'endpoint_mode' in updates and len(updates) <= 2 else 'mcp_config_updated'
            operations.event(store, actor['id'], actor['id'], audit_action)
        apply_runtime_config(app, updated)
        return RedirectResponse('/admin?view=mcp&saved=1', 303)
