import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from job_radar.platform.bot import controller
from job_radar.platform.models import Criterion, Settings, fingerprint
from job_radar.platform.providers import OPENROUTER_MODELS, OPENROUTER_JEV_MODELS, UNAVAILABLE_TEXT_MODELS
from job_radar.platform.provider_protocol import CODES as PROVIDER_CODES, SCOPES as PROVIDER_SCOPES
from job_radar.platform.security import DUMMY_HASH, SECRET_KINDS, Vault, digest, password_hash, password_matches
from job_radar.platform.service import estimate_work, inbox, safe_url
from job_radar.platform.queue import QUEUE_REASONS
from job_radar.platform import companies
from job_radar.platform.store import Store
from job_radar.storage.repository import now

ROOT = Path(__file__).parent


def login_destination(value):
    # Only known local workspace/run links survive authentication; never accept arbitrary
    # redirect URLs, encoded separators, backslashes or protocol-relative hosts.
    if isinstance(value, str) and (value in {"/runs", "/preferences", "/connections", "/companies"} or re.fullmatch(r"/companies/[0-9]{1,10}", value)):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"/runs/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?:\?(?:job|page)=[0-9]{1,10})?(?:#job-[0-9]+)?", value):
        return "/"
    if "?job=" in value and "#" not in value:
        value += "#job-" + str(int(value.split("?job=")[1]))
    return value


def create_app(db_path=None, key_path=None, secure_cookies=None):
    db_path = str(db_path or os.getenv("JOB_RADAR_DB", "data/job-radar.sqlite3"))
    key_path = key_path or os.getenv("JOB_RADAR_MASTER_KEY_FILE", "data/master.key")
    secure_cookies = secure_cookies if secure_cookies is not None else os.getenv("JOB_RADAR_SECURE_COOKIES", "false").lower() == "true"
    public_origin = os.getenv("JOB_RADAR_PUBLIC_ORIGIN", "").rstrip("/")
    with Store(db_path) as initial:
        if not Path(key_path).exists() and initial.db.execute("SELECT 1 FROM user_secrets LIMIT 1").fetchone():
            raise ValueError("Master key is missing for existing credentials; restore it from backup")
        vault = Vault(key_path)
    app = FastAPI(title="Job Radar", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db_path, app.state.vault = db_path, vault
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv("JOB_RADAR_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(","))
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    templates = Jinja2Templates(directory=ROOT / "templates")
    templates.env.globals["queue_reasons"] = QUEUE_REASONS

    @app.middleware("http")
    async def security(request, call_next):
        request.state.user = None
        token = request.cookies.get("jr_session", "")
        if token:
            with Store(db_path) as store:
                request.state.user = store.session(token)
        if request.method == "POST" and int(request.headers.get("content-length", "0")) > 128000:
            return HTMLResponse("Request too large", status_code=413)
        response = await call_next(request)
        response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "Cache-Control": "no-store", "Permissions-Policy": "camera=(), microphone=(), geolocation=()"})
        if secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def render(request, name, **context):
        return templates.TemplateResponse(request=request, name=name, context={"user": request.state.user, "csrf": request.state.user["csrf"] if request.state.user else request.cookies.get("jr_login_csrf", ""), "active": name.split(".")[0], "public_origin": public_origin or str(request.base_url).rstrip("/"), **context})

    def auth(request, admin=False):
        user = request.state.user
        if not user:
            raise HTTPException(401, "Sign in to continue")
        if admin and not user["is_admin"]:
            raise HTTPException(403, "Administrator access required")
        return user

    async def form(request, authenticated=True):
        data = await request.form(max_fields=200, max_files=0)
        if authenticated:
            expected = auth(request)["csrf"]
        else:
            expected = request.cookies.get("jr_login_csrf", "")
        origin = request.headers.get("origin")
        if origin and origin != (public_origin or str(request.base_url).rstrip("/")):
            raise HTTPException(403, "Origin check failed")
        if not expected or not secrets.compare_digest(str(data.get("csrf", "")), expected):
            raise HTTPException(403, "Form expired. Reload the page and try again.")
        return data

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        if exc.status_code == 401:
            destination = login_destination(request.url.path + ("?" + request.url.query if request.url.query else ""))
            if request.method == "GET" and destination != "/":
                return RedirectResponse("/login?" + urlencode({"next": destination}), status_code=303)
            return RedirectResponse("/login", status_code=303)
        return templates.TemplateResponse(request=request, name="error.html", context={"user": request.state.user, "error": exc.detail, "code": exc.status_code}, status_code=exc.status_code)

    @app.exception_handler(ValidationError)
    async def invalid(request, exc):
        # Pydantic's default error representation can echo submitted credentials or profile text.
        return templates.TemplateResponse(request=request, name="error.html", context={"user": request.state.user, "error": "Check the submitted values and allowed ranges, then try again.", "code": 400}, status_code=400)

    @app.exception_handler(ValueError)
    async def value_error(request, exc):
        allowed = {"An active run is already queued for your account", "Invalid credential", "Credential could not be unlocked", "Enter a valid email", "Enter a valid email address", "Use a password of 12–256 characters", "An account already exists for this email"}
        message = str(exc) if str(exc) in allowed else "Check the submitted values and allowed ranges, then try again."
        return templates.TemplateResponse(request=request, name="error.html", context={"user": request.state.user, "error": message, "code": 400}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        return HTMLResponse("Invalid request", status_code=400)

    @app.get("/healthz")
    async def health():
        with Store(db_path) as store:
            store.db.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get("/login")
    async def login_page(request: Request):
        destination = login_destination(request.query_params.get("next"))
        if request.state.user:
            return RedirectResponse(destination, 303)
        token = secrets.token_urlsafe(32)
        with Store(db_path) as store:
            empty = not store.db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        response = render(request, "login.html", csrf=token, empty=empty, destination=destination)
        response.set_cookie("jr_login_csrf", token, httponly=True, secure=secure_cookies, samesite="strict", max_age=3600)
        return response

    @app.post("/login")
    async def login(request: Request):
        data = await form(request, False)
        email, password = str(data.get("email", "")).lower().strip()[:254], str(data.get("password", ""))
        key = digest((request.client.host if request.client else "unknown") + ":" + email)
        ip_key = digest("ip:" + (request.client.host if request.client else "unknown"))
        with Store(db_path) as store:
            for attempt_key, limit in [(key, 10), (ip_key, 50)]:
                attempt = store.db.execute("SELECT * FROM login_attempts WHERE key=?", (attempt_key,)).fetchone()
                if attempt and attempt["reset_at"] > time.time() and attempt["failures"] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
            row = store.db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            valid = password_matches(row["password_hash"] if row else DUMMY_HASH, password)
            if not row or not valid or not row["active"]:
                with store.db:
                    for attempt_key in [key, ip_key]:
                        store.db.execute("INSERT INTO login_attempts VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN reset_at<? THEN 1 ELSE failures+1 END,reset_at=CASE WHEN reset_at<? THEN excluded.reset_at ELSE reset_at END", (attempt_key, time.time()+900, time.time(), time.time()))
                raise HTTPException(400, "Email or password was not accepted.")
            token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
            with store.db:
                store.db.execute("DELETE FROM login_attempts WHERE key=?", (key,))
                store.db.execute("DELETE FROM sessions WHERE expires_at<?", (time.time(),))
                store.db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (digest(token), row["id"], csrf, time.time()+604800))
        response = RedirectResponse(login_destination(data.get("next")), 303)
        response.set_cookie("jr_session", token, httponly=True, secure=secure_cookies, samesite="lax", max_age=604800)
        response.delete_cookie("jr_login_csrf")
        return response

    @app.post("/logout")
    async def logout(request: Request):
        await form(request)
        with Store(db_path) as store, store.db:
            store.db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get("jr_session", "")),))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    @app.get("/join/{token}")
    async def join_page(request: Request, token: str):
        with Store(db_path) as store:
            invite = store.db.execute("SELECT email FROM invitations WHERE token_hash=? AND expires_at>? AND used_at IS NULL", (digest(token), time.time())).fetchone()
        if not invite:
            raise HTTPException(404, "Invitation is invalid or expired")
        csrf = secrets.token_urlsafe(32)
        response = render(request, "login.html", joining=True, email=invite[0], token=token, csrf=csrf)
        response.set_cookie("jr_login_csrf", csrf, httponly=True, secure=secure_cookies, samesite="strict", max_age=3600)
        return response

    @app.post("/join/{token}")
    async def join(request: Request, token: str):
        data = await form(request, False)
        password = str(data.get("password", ""))
        encoded = password_hash(password)
        with Store(db_path) as store, store.db:
            store.db.execute("BEGIN IMMEDIATE")
            invite = store.db.execute("SELECT email FROM invitations WHERE token_hash=? AND expires_at>? AND used_at IS NULL", (digest(token), time.time())).fetchone()
            if not invite:
                raise HTTPException(404, "Invitation is invalid or expired")
            import uuid
            uid = str(uuid.uuid4())
            try:
                store.db.execute("INSERT INTO users (id,email,password_hash,created_at) VALUES (?,?,?,?)", (uid, invite[0], encoded, now()))
            except sqlite3.IntegrityError:
                raise HTTPException(400, "An account already exists for this invitation.") from None
            store.db.execute("INSERT INTO user_settings VALUES (?,?,?)", (uid, Settings().model_dump_json(), now()))
            store.db.execute("UPDATE invitations SET used_at=? WHERE token_hash=?", (now(), digest(token)))
        return RedirectResponse("/login", 303)

    @app.get("/")
    async def home(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            items = inbox(store, user["id"], settings)
            spending = store.spending(user["id"])
        counts = {"total": len(items), "matches": sum(j["ranking"]["status"] == "match" and not j["pending"] for j in items), "review": sum(j["ranking"]["status"] == "review" for j in items), "pending": sum(j["pending"] or j["stale"] for j in items)}
        q = request.query_params.get("q", "").lower()[:200]
        view = request.query_params.get("view", "all")
        order = request.query_params.get("sort", "match")
        label = request.query_params.get("label", "").lower()[:100]
        segment = request.query_params.get("segment", "")[:10]
        if segment:
            with Store(db_path) as store:
                ids = {r[0] for r in store.db.execute("SELECT job_id FROM job_search_matches WHERE search_id=?", (segment,))}
            items = [j for j in items if j["id"] in ids]
        after = request.query_params.get("after", "")[:10]
        items = [j for j in items if (not q or q in (j["title"] + " " + j["company"] + " " + j["notes"]).lower()) and (not label or label in str(j["labels"] + j['company_marks']['labels'] + list(j["criterion_values"].values())).lower()) and (not after or j["first_seen_at"][:10] >= after)]
        if view in {"new", "saved", "dismissed", "snoozed"}:
            items = [j for j in items if j["state"] == view]
        elif view == "pending":
            items = [j for j in items if j["pending"] or j["stale"]]
        elif view == "hybrid":
            items = [j for j in items if j["criterion_values"].get("work_mode") == "hybrid"]
        elif view in {"match", "review", "excluded"}:
            items = [j for j in items if j["ranking"]["status"] == view]
        if view not in {"dismissed", "snoozed"}:
            today = now()[:10]
            items = [j for j in items if j["state"] != "dismissed" and (j["state"] != "snoozed" or j["snoozed_until"] and j["snoozed_until"] <= today)]
        def sort_key(job):
            if order == "newest":
                return -(job["queue"]["age_days"] if job["queue"]["age_days"] is not None else 100000)
            value = job["ranking"]["match"] if order == "match" else job["effective_overrides"].get(order, job["criterion_values"].get(order))
            return value if isinstance(value, (int, float)) else -1
        items.sort(key=sort_key, reverse=True)
        page = max(1, min(int(request.query_params.get("page", "1")) if request.query_params.get("page", "1").isdigit() else 1, 10000))
        total = len(items)
        return render(request, "inbox.html", jobs=items[(page-1)*24:page*24], counts=counts, settings=settings, spending=spending, q=q, view=view, sort=order, label=label, segment=segment, after=after, page=page, pages=max(1, (total+23)//24), filtered=total)

    @app.get("/jobs/{job_id}")
    async def detail(request: Request, job_id: int):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            job = next((j for j in inbox(store, user["id"], settings) if j["id"] == job_id), None)
            if not job:
                raise HTTPException(404, "Vacancy not found")
            sources = store.company_sources(user["id"], job["company"], job_id)
            company_choices = [dict(r) for r in store.db.execute("SELECT id,source_name FROM companies ORDER BY source_name")]
            products = [p for p in companies.visible_products(store, user["id"], job["company_record"]["id"]) if not p['public']] if job["company_record"] else []
            history = [dict(r) for r in store.db.execute("SELECT id,created_at,evaluation_key FROM evaluations WHERE user_id=? AND job_id=? ORDER BY created_at DESC,id DESC", (user["id"], job_id))]
        return render(request, "detail.html", job=job, settings=settings, sources=[s for s in sources if type(s["id"]) is int], history=history, company_choices=company_choices, products=products, criteria={c.id: c for c in settings.criteria})

    @app.post("/jobs/{job_id}/company")
    async def link_company(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            if data.get("action") == "reset":
                with store.db:
                    store.db.execute("DELETE FROM company_job_links WHERE user_id=? AND job_id=?", (user["id"], job_id))
            else:
                companies.link_job(store, user["id"], job_id, int(data.get("company_id", "0")), int(data["product_id"]) if data.get("product_id") else None)
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.get("/companies")
    async def company_library(request: Request):
        user = auth(request)
        query = request.query_params.get("q", "")[:200]
        page_value = request.query_params.get("page", "1")
        page = max(1, min(int(page_value) if page_value.isdigit() and len(page_value) < 6 else 1, 10000))
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            items = companies.listing(store, user["id"], settings, query)
            priorities = {}
            for job in inbox(store, user["id"], settings):
                company = job["company_record"]
                if company and job["state"] not in {"dismissed", "snoozed"}:
                    priorities[company["id"]] = max(priorities.get(company["id"], 0), 20 if job["state"] == "saved" else job["ranking"]["match"] or 0)
            items.sort(key=lambda c: priorities.get(c["id"], 0), reverse=True)
        return render(request, "companies.html", companies=items[(page-1)*24:page*24], query=query, total=len(items), page=page, pages=max(1, (len(items)+23)//24))

    @app.get("/companies/{company_id}")
    async def company_detail(request: Request, company_id: int):
        user = auth(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Company not found")
            settings = store.settings(user["id"])
            observations = companies.visible_observations(store, user["id"], company_id)
            marks = companies.marks(store, user['id'], company_id)
            history = [o for o in companies.visible_observations(store, user["id"], company_id, active_only=False) if not o["active"]]
            products = companies.visible_products(store, user["id"], company_id)
            aliases = [r[0] for r in store.db.execute("SELECT source_name FROM company_aliases WHERE company_id=? ORDER BY source_name", (company_id,))]
            identities = [dict(r) for r in store.db.execute("SELECT id,source_name FROM companies ORDER BY source_name")]
            parent = store.db.execute("SELECT id,source_name FROM companies WHERE id=?", (row["parent_id"],)).fetchone()
            attempts = [dict(r) for r in store.db.execute("SELECT * FROM company_research_attempts WHERE user_id=? AND company_id=? ORDER BY id DESC LIMIT 10", (user["id"], company_id))]
            jobs = [j for j in inbox(store, user["id"], settings) if j["company_record"] and j["company_record"]["id"] == company_id]
            editing = next((o for o in observations if str(o["id"]) == request.query_params.get("edit") and o["owner_id"] == user["id"]), None)
            for attempt in attempts:
                attempt['sources'] = json.loads(attempt['sources_json'])
        return render(request, "company.html", company=dict(row), observations=observations, products=products, attempts=attempts, jobs=jobs,
                      fields=companies.FIELDS, marks=marks, rating_names=companies.RATING_NAMES, settings=settings, editing=editing,
                      history=history, aliases=aliases, identities=identities, parent=dict(parent) if parent else None)

    @app.post('/companies/{company_id}/marks')
    async def company_marks(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        ratings = {}
        for key in companies.RATING_NAMES:
            value = str(data.get('rating_' + key, '')).strip()
            if value:
                ratings[key] = 'unknown' if value == 'unknown' else float(value)
        item = companies.CompanyMarks(labels=[label.strip() for label in str(data.get('labels', '')).split(',') if label.strip()],
                                      notes=str(data.get('notes', '')), ratings=ratings)
        with Store(db_path) as store:
            if not store.db.execute('SELECT 1 FROM companies WHERE id=?', (company_id,)).fetchone():
                raise HTTPException(404, 'Company not found')
            companies.save_marks(store, user['id'], company_id, item)
        return RedirectResponse(f'/companies/{company_id}?saved=1#marks', 303)

    @app.post("/companies/{company_id}/identity")
    async def company_identity(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        if not user["is_admin"]:
            raise HTTPException(403, "Only administrators can confirm shared company identity")
        website = companies.official_website(str(data.get("website", "")))
        if companies.restricted(website):
            raise HTTPException(400, "Use the company's official website")
        with Store(db_path) as store, store.db:
            old = store.db.execute("SELECT website FROM companies WHERE id=?", (company_id,)).fetchone()
            if not old:
                raise HTTPException(404, "Company not found")
            if old[0] != website:
                store.db.execute("UPDATE company_observations SET active=0 WHERE company_id=? AND owner_id IS NULL", (company_id,))
                store.db.execute("UPDATE company_products SET active=0 WHERE company_id=? AND owner_id IS NULL", (company_id,))
                store.db.execute("UPDATE companies SET researched_at=NULL WHERE id=?", (company_id,))
            store.db.execute("UPDATE companies SET website=?,identity_status='confirmed',updated_at=? WHERE id=?", (website, now(), company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/relationships")
    async def company_relationships(request: Request, company_id: int):
        user = auth(request, admin=True)
        data = await form(request)
        parent_id = int(data["parent_id"]) if data.get("parent_id") else None
        alias_id = int(data["alias_id"]) if data.get("alias_id") else None
        with Store(db_path) as store, store.db:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            seen = {company_id}
            cursor = parent_id
            while cursor:
                if cursor in seen:
                    raise HTTPException(400, "Company relationships must not contain cycles")
                seen.add(cursor)
                row = store.db.execute("SELECT parent_id FROM companies WHERE id=?", (cursor,)).fetchone()
                if not row:
                    raise HTTPException(400, "Parent company not found")
                cursor = row[0]
            if alias_id:
                alias = store.db.execute("SELECT source_name FROM companies WHERE id=?", (alias_id,)).fetchone()
                target = store.db.execute("SELECT 1 FROM company_aliases a JOIN companies c ON c.source_name=a.source_name WHERE c.id=? AND a.company_id<>?", (company_id, company_id)).fetchone()
                if not alias or alias_id == company_id or target:
                    raise HTTPException(400, "Choose a source name and a canonical company")
                store.db.execute("UPDATE company_aliases SET company_id=? WHERE company_id=?", (company_id, alias_id))
                store.db.execute("INSERT INTO company_aliases VALUES (?,?) ON CONFLICT(source_name) DO UPDATE SET company_id=excluded.company_id", (alias[0], company_id))
            store.db.execute("UPDATE companies SET parent_id=?,updated_at=? WHERE id=?", (parent_id, now(), company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/aliases/{alias_id}/reset")
    async def reset_company_alias(request: Request, company_id: int, alias_id: int):
        auth(request, admin=True)
        await form(request)
        with Store(db_path) as store, store.db:
            row = store.db.execute("SELECT source_name FROM companies WHERE id=?", (alias_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Source company not found")
            store.db.execute("UPDATE company_aliases SET company_id=? WHERE source_name=? AND company_id=?", (alias_id, row[0], company_id))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/observations")
    async def company_observation(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        values = {k: str(data.get(k, "")) for k in ("field", "text", "source_url", "source_kind", "scope", "unit")}
        values["source_kind"] = str(data.get("source_kind", "user_observation"))
        for key in ("value", "scale", "review_count", "as_of"):
            values[key] = data.get(key) or None
        ttl = int(data.get("ttl", "90"))
        if not 7 <= ttl <= 365:
            raise HTTPException(400, "Use a refresh interval of 7–365 days")
        item = companies.Observation.model_validate(values)
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            companies.save_observation(store, company_id, user["id"], item, ttl)
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/products")
    async def company_product(request: Request, company_id: int):
        user = auth(request)
        data = await form(request)
        item = companies.Product(name=str(data.get("name", "")), description=str(data.get("description", "")), source_url=str(data.get("source_url", "")),
                                 labels=[x.strip() for x in str(data.get("labels", "")).split(",") if x.strip()])
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM companies WHERE id=?", (company_id,)).fetchone():
                raise HTTPException(404, "Company not found")
            companies.save_product(store, company_id, user["id"], item)
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.post("/companies/{company_id}/{kind}/{record_id}/archive")
    async def archive_company_record(request: Request, company_id: int, kind: str, record_id: int):
        user = auth(request)
        await form(request)
        table = {"observations": "company_observations", "products": "company_products"}.get(kind)
        if not table:
            raise HTTPException(404, "Evidence not found")
        with Store(db_path) as store, store.db:
            store.db.execute(f"UPDATE {table} SET active=0 WHERE id=? AND company_id=? AND owner_id=?", (record_id, company_id, user["id"]))
        return RedirectResponse(f"/companies/{company_id}?saved=1", 303)

    @app.get("/jobs/{job_id}/evaluations/{evaluation_id}")
    async def evaluation_history(request: Request, job_id: int, evaluation_id: int):
        user = auth(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT result_json,config_json,created_at,run_id,input_hash FROM evaluations WHERE id=? AND job_id=? AND user_id=?", (evaluation_id, job_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(404, "Assessment not found")
        return JSONResponse({"assessment": json.loads(row["result_json"]), "configuration": json.loads(row["config_json"]), "created_at": row["created_at"], "run_id": row["run_id"], "input_hash": row["input_hash"]})

    @app.post("/jobs/{job_id}")
    async def feedback(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        state = str(data.get("state", "new"))
        if state not in {"new", "saved", "dismissed", "snoozed"}:
            raise HTTPException(400, "Invalid state")
        notes = str(data.get("notes", ""))[:6000]
        labels = [x.strip()[:80] for x in str(data.get("labels", "")).split(",") if x.strip()][:20]
        snoozed = str(data.get("snoozed_until", "")) or None
        if snoozed:
            from datetime import date
            date.fromisoformat(snoozed)
        if state == "snoozed" and not snoozed:
            raise HTTPException(400, "Choose a snooze date")
        with Store(db_path) as store:
            if not store.db.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone():
                raise HTTPException(404, "Vacancy not found")
            overrides = {}
            for c in store.settings(user["id"]).criteria:
                value = str(data.get("override_"+c.id, "")).strip()
                if value:
                    if c.kind == "rating" and value != "unknown":
                        value = float(value)
                        if not 0 <= value <= 10:
                            raise HTTPException(400, "Rating must be 0–10")
                    elif c.kind != "rating" and value not in ({"met", "unmet", "unknown"} if c.kind == "requirement" else set(c.options) | {"unknown"}):
                        raise HTTPException(400, "Invalid override")
                    overrides[c.id] = value
            with store.db:
                store.db.execute("INSERT INTO user_jobs VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(user_id,job_id) DO UPDATE SET state=excluded.state,notes=excluded.notes,labels_json=excluded.labels_json,overrides_json=excluded.overrides_json,snoozed_until=excluded.snoozed_until,updated_at=excluded.updated_at", (user["id"], job_id, state, notes, json.dumps(labels), json.dumps(overrides), snoozed, now()))
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.post("/jobs/{job_id}/sources")
    async def add_source(request: Request, job_id: int):
        user = auth(request)
        data = await form(request)
        url, text = safe_url(str(data.get("url", ""))[:2000]), str(data.get("text", "")).strip()
        if not url or not 10 <= len(text) <= 6000:
            raise HTTPException(400, "Add an HTTP(S) source link and 10–6000 characters of evidence.")
        with Store(db_path) as store, store.db:
            row = store.db.execute("SELECT id,company FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Vacancy not found")
            entity = companies.for_job(store, user["id"], dict(row))
            name = entity["source_name"] if entity else row["company"]
            store.db.execute("INSERT INTO company_evidence (user_id,company,text,source_url,observed_at) VALUES (?,?,?,?,?) ON CONFLICT(user_id,company,source_url) DO UPDATE SET text=excluded.text,observed_at=excluded.observed_at", (user["id"], name, text, url, now()))
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.post("/jobs/{job_id}/sources/{source_id}/delete")
    async def delete_source(request: Request, job_id: int, source_id: int):
        user = auth(request)
        await form(request)
        with Store(db_path) as store, store.db:
            store.db.execute("DELETE FROM company_evidence WHERE id=? AND user_id=?", (source_id, user["id"]))
        return RedirectResponse(f"/jobs/{job_id}", 303)

    @app.get("/preferences")
    async def preferences(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
        return render(request, "preferences.html", settings=settings)

    @app.post("/preferences")
    async def save_preferences(request: Request):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            values = store.settings(user["id"]).model_dump()
            for key in ["background", "country", "currency", "product_interests"]:
                values[key] = str(data.get(key, ""))
            for key in ["salary_min", "salary_max"]:
                values[key] = int(data.get(key, 0))
            values["minimum_coverage"] = float(data.get("minimum_coverage", .5))
            for c in values["criteria"]:
                c["weight"] = float(data.get("weight_"+c["id"], c["weight"]))
            store.save_settings(user["id"], Settings.model_validate(values))
        return RedirectResponse("/preferences?saved=1", 303)

    @app.get("/criteria")
    async def criteria_page(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
        return render(request, "criteria.html", settings=settings)

    @app.post("/criteria/{criterion_id}")
    async def save_criterion(request: Request, criterion_id: str):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            settings = store.settings(user["id"])
            if criterion_id == "new":
                criterion_id = str(data.get("id", ""))
                if any(c.id == criterion_id for c in settings.criteria):
                    raise HTTPException(400, "Choose a new, unique criterion ID")
            if data.get("action") == "delete":
                settings.criteria = [c for c in settings.criteria if c.id != criterion_id]
            else:
                values = {k: str(data.get(k, "")) for k in ["name", "kind", "instructions", "low", "middle", "high"]}
                values.update(id=criterion_id, enabled=data.get("enabled") == "on", weight=float(data.get("weight", 1)), options=[x.strip() for x in str(data.get("options", "")).split(",") if x.strip()])
                criterion = Criterion.model_validate(values)
                settings.criteria = [c for c in settings.criteria if c.id != criterion_id] + [criterion]
            settings = Settings.model_validate(settings.model_dump())
            store.save_settings(user["id"], settings)
        return RedirectResponse("/criteria?saved=1", 303)

    @app.get("/connections")
    async def connections(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            settings, credentials = store.settings(user["id"]), store.secret_status(user["id"])
            binding = store.db.execute("SELECT a.error AS account_error,b.error,b.last_poll FROM telegram_command_accounts a JOIN telegram_bot_state b ON b.bot_key=a.bot_key WHERE a.user_id=?", (user["id"],)).fetchone()
            command_status = "Disabled"
            if settings.telegram_commands_enabled:
                if "telegram" not in credentials or not controller(settings):
                    command_status = "Needs a saved bot token and a positive private controller ID"
                elif binding and binding["account_error"]:
                    command_status = "This bot and controller belong to multiple accounts; use distinct private controller IDs"
                elif binding and binding["error"]:
                    command_status = {"webhook_active": "An existing webhook prevents polling; it was left unchanged", "polling_conflict": "Another listener is using this bot; keep only one active deployment"}.get(binding["error"], "Telegram unavailable; the listener will reconnect")
                elif binding and binding["last_poll"] and time.time()-binding["last_poll"] < 90:
                    command_status = "Listening · /run /links /history /help"
                else:
                    command_status = "Waiting for the web listener"
        return render(request, "connections.html", settings=settings, credentials=credentials, command_status=command_status, openrouter_models=OPENROUTER_MODELS, openrouter_jev_models=OPENROUTER_JEV_MODELS, unavailable_text_models=UNAVAILABLE_TEXT_MODELS)

    @app.post("/connections/credentials/{kind}")
    async def credential(request: Request, kind: str):
        user = auth(request)
        data = await form(request)
        if kind not in SECRET_KINDS:
            raise HTTPException(404, "Connection not found")
        with Store(db_path) as store:
            if data.get("action") == "delete":
                with store.db:
                    store.db.execute("DELETE FROM user_secrets WHERE user_id=? AND kind=?", (user["id"], kind))
            elif str(data.get("token", "")).strip():
                store.save_secret(user["id"], kind, str(data["token"]).strip(), vault)
        return RedirectResponse("/connections?saved=1", 303)

    @app.post("/connections")
    async def save_connections(request: Request):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            values = store.settings(user["id"]).model_dump()
            for key in ["screening", "telegram_chat", "telegram_command_user"]:
                values[key] = str(data.get(key, ""))
            for key in ["openrouter_model", "openrouter_jev_model"]:
                values[key] = str(data.get(key, values[key]))
            for key in ["summaries", "auto_reject", "telegram_enabled", "telegram_commands_enabled", "notify_review", "notify_quiet"]:
                values[key] = data.get(key) == "on"
            for key in ["max_jobs", "collection_limit", "notification_limit", "queue_fresh_days", "queue_max_age_days", "queue_backlog_percent"]:
                values[key] = int(data.get(key, values[key]))
            for key in ["run_budget", "monthly_budget", "reject_threshold", "notification_min"]:
                values[key] = float(data.get(key, values[key]))
            store.save_settings(user["id"], Settings.model_validate(values))
        return RedirectResponse("/connections?saved=1", 303)

    @app.get("/runs")
    async def runs_page(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            runs = [dict(r) for r in store.db.execute("SELECT r.*,COALESCE((SELECT SUM(COALESCE(charged_usd,reserved_usd)) FROM usage_ledger l WHERE l.run_id=r.id AND l.user_id=?),0) AS cost FROM app_runs r WHERE user_id=? ORDER BY created_at DESC LIMIT 50", (user["id"], user["id"]))]
            for r in runs:
                r["progress"] = json.loads(r["progress_json"])
            deliveries = [dict(r) for r in store.db.execute("SELECT d.id,d.status,d.created_at,d.message_id,r.status AS run_status FROM deliveries d JOIN app_runs r ON r.id=d.run_id WHERE d.user_id=? ORDER BY d.id DESC LIMIT 20", (user["id"],))]
            heartbeat = store.db.execute("SELECT heartbeat FROM worker_state WHERE id=1").fetchone()
            estimate = estimate_work(store, user["id"], store.settings(user["id"]))
            usage = [dict(r) for r in store.db.execute("SELECT provider,status,reserved_usd,charged_usd,input_tokens,output_tokens,created_at FROM usage_ledger WHERE user_id=? ORDER BY id DESC LIMIT 25", (user["id"],))]
        return render(request, "runs.html", runs=runs, deliveries=deliveries, usage=usage, estimate=estimate, worker_online=bool(heartbeat and time.time()-heartbeat[0] < 180), running=any(r["status"] in {"queued", "running", "cancel_requested"} for r in runs))

    @app.post("/runs")
    async def start_run(request: Request):
        user = auth(request)
        data = await form(request)
        target = int(data["job_id"]) if data.get("job_id") else None
        with Store(db_path) as store:
            if target and not store.db.execute("SELECT 1 FROM jobs WHERE id=?", (target,)).fetchone():
                raise HTTPException(404, "Vacancy not found")
            store.enqueue(user["id"], str(data.get("mode", "evaluate")), target)
        return RedirectResponse("/runs", 303)

    @app.get("/runs/{run_id}")
    async def run_detail(request: Request, run_id: str):
        user = auth(request)
        with Store(db_path) as store:
            raw = store.db.execute("SELECT * FROM app_runs WHERE id=? AND user_id=?", (run_id, user["id"])).fetchone()
            if not raw:
                raise HTTPException(404, "Run not found")
            run = dict(raw)
            run["progress"] = json.loads(run["progress_json"])
            results = store.run_results(user["id"], run_id)
            provider_requests = store.provider_diagnostics(user['id'], run_id)
            research = [dict(r) for r in store.db.execute("SELECT a.*,c.source_name FROM company_research_attempts a JOIN companies c ON c.id=a.company_id WHERE a.user_id=? AND a.run_id=? ORDER BY a.id", (user["id"], run_id))]
            for attempt in research:
                attempt['sources'] = json.loads(attempt['sources_json'])
            results.sort(key=lambda j: (not j["pending"], j["match"] if j["match"] is not None else -1), reverse=True)
            deliveries = []
            for raw in store.db.execute("SELECT id,status,payload_json FROM deliveries WHERE run_id=? AND user_id=? ORDER BY id", (run_id, user["id"])):
                payload = json.loads(raw["payload_json"])
                deliveries.append({"id": raw["id"], "status": raw["status"], "sent": payload.get("sent_count", 1 if raw["status"] == "sent" else 0), "total": len(payload.get("messages") or [None])})
            original_run = None
            if run["retry_delivery_id"]:
                row = store.db.execute("SELECT run_id FROM deliveries WHERE id=? AND user_id=?", (run["retry_delivery_id"], user["id"])).fetchone()
                original_run = row[0] if row else None
        page_param = request.query_params.get("page", "1")
        page = max(1, min(int(page_param) if page_param.isdigit() and len(page_param) < 6 else 1, max(1, (len(results)+23)//24)))
        target = request.query_params.get("job", "")
        if target.isdigit() and len(target) <= 10:
            position = next((i for i, j in enumerate(results) if j["id"] == int(target)), None)
            if position is not None:
                page = position // 24 + 1
        historical = json.loads(run["settings_json"])
        return render(request, "run_detail.html", run=run, results=results[(page-1)*24:page*24], total=len(results), page=page,
                      pages=max(1, (len(results)+23)//24), deliveries=deliveries, original_run=original_run,
                      research=research, provider_requests=provider_requests, provider_codes=PROVIDER_CODES, provider_scopes=PROVIDER_SCOPES,
                      criteria={c["id"]: c for c in historical.get("criteria", []) if isinstance(c, dict) and isinstance(c.get("id"), str)})

    @app.post("/runs/{run_id}/cancel")
    async def cancel_run(request: Request, run_id: str):
        user = auth(request)
        await form(request)
        with Store(db_path) as store, store.db:
            store.db.execute("UPDATE app_runs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancel_requested' END WHERE id=? AND user_id=? AND status IN ('queued','running')", (run_id, user["id"]))
        return RedirectResponse("/runs", 303)

    @app.post("/deliveries/{delivery_id}/retry")
    async def retry_delivery(request: Request, delivery_id: int):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            allowed = ["failed", "queued", "uncertain"] if data.get("accept_duplicate") == "on" else ["failed", "queued"]
            row = store.db.execute("SELECT d.status,r.status AS run_status FROM deliveries d JOIN app_runs r ON r.id=d.run_id WHERE d.id=? AND d.user_id=?", (delivery_id, user["id"])).fetchone()
            if not row or row["status"] not in allowed or row["run_status"] in {"queued", "running", "cancel_requested"}:
                raise HTTPException(400, "For an uncertain delivery, acknowledge that retrying may send a duplicate.")
            store.enqueue(user["id"], "notify", retry_delivery_id=delivery_id, accept_duplicate=data.get("accept_duplicate") == "on")
        return RedirectResponse("/runs", 303)

    @app.get("/export")
    async def export(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            jobs = inbox(store, user["id"])
        return JSONResponse([{k: j[k] for k in ["id", "public_slug", "title", "company", "url", "state", "notes", "labels", "overrides", "company_marks", "effective_overrides", "assessment", "ranking", "stale"]} for j in jobs], headers={"Content-Disposition": 'attachment; filename="job-radar.json"'})

    @app.get("/account")
    async def account(request: Request):
        user = auth(request)
        with Store(db_path) as store:
            users = [dict(r) for r in store.db.execute("SELECT id,email,is_admin,active FROM users ORDER BY created_at")] if user["is_admin"] else []
        return render(request, "account.html", users=users)

    @app.post("/account/password")
    async def change_password(request: Request):
        user = auth(request)
        data = await form(request)
        with Store(db_path) as store:
            row = store.db.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
            if not password_matches(row[0], str(data.get("current", ""))):
                raise HTTPException(400, "Current password was not accepted")
            encoded = password_hash(str(data.get("password", "")))
            with store.db:
                store.db.execute("UPDATE users SET password_hash=? WHERE id=?", (encoded, user["id"]))
                store.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        response = RedirectResponse("/login", 303)
        response.delete_cookie("jr_session")
        return response

    @app.post("/account/invite")
    async def invitation(request: Request):
        user = auth(request, True)
        data = await form(request)
        with Store(db_path) as store:
            token = store.invite(user["id"], str(data.get("email", "")))
        return render(request, "invitation.html", invitation_path=f"/join/{token}")

    @app.post("/account/users/{user_id}/toggle")
    async def toggle_user(request: Request, user_id: str):
        user = auth(request, True)
        await form(request)
        if user_id == user["id"]:
            raise HTTPException(400, "You cannot disable your own account")
        with Store(db_path) as store, store.db:
            store.db.execute("UPDATE users SET active=1-active WHERE id=?", (user_id,))
            store.db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            store.db.execute("UPDATE app_runs SET status='cancelled' WHERE user_id=? AND status='queued'", (user_id,))
        return RedirectResponse("/account", 303)

    return app
