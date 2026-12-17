"""OAuth2 local e enforcement de permissoes do Keyrock (PDP)."""
import os
import secrets
import time
from threading import RLock
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

router = APIRouter(prefix="/auth", tags=["Seguranca"])
BEARER = HTTPBearer(auto_error=False)
SESSION_COOKIE = "nst_session"
STATE_COOKIE = "nst_oauth_state"
KEYROCK_WEB_COOKIES = ("session", "session.sig")
LOCK = RLock()
PENDING = {}
LOGIN_DESTINATIONS = {"frontend": "http://localhost:5173/", "grafana": "http://localhost:3000/d/natal-reposicao"}
SESSIONS = {}
STATE_TTL = 300
SESSION_TTL = 3600
MAX_ENTRIES = 1000


def settings():
    base = os.getenv("KEYROCK_URL", "http://localhost:3005").rstrip("/")
    client = os.getenv("KEYROCK_CLIENT_ID")
    secret = os.getenv("KEYROCK_CLIENT_SECRET")
    redirect = os.getenv("KEYROCK_REDIRECT_URI", "http://localhost:8000/auth/callback")
    if not client or not secret or base not in ("http://localhost:3005", "http://127.0.0.1:3005") or redirect != "http://localhost:8000/auth/callback":
        raise HTTPException(503, "Configuracao local do Keyrock indisponivel.")
    return base, client, secret, redirect


def unauthorized():
    return HTTPException(401, "Autenticacao necessaria ou token invalido.", headers={"WWW-Authenticate": "Bearer"})


def upstream(method, path, **kwargs):
    base, _, _, _ = settings()
    try:
        return requests.request(method, base + path, timeout=10, allow_redirects=False, **kwargs)
    except requests.RequestException:
        # Nao registrar excecoes/URLs: /user recebe token na query.
        raise HTTPException(503, "Keyrock temporariamente indisponivel.") from None


def json_object(response):
    try:
        body = response.json()
    except ValueError:
        raise HTTPException(502, "Resposta invalida do Keyrock.") from None
    if not isinstance(body, dict):
        raise HTTPException(502, "Resposta invalida do Keyrock.")
    return body


def lookup(token, method=None, resource=None):
    _, client, _, _ = settings()
    params = {"access_token": token}
    if method is not None:
        params.update(app_id=client, action=method, resource=resource)
    r = upstream("GET", "/user", params=params)
    if r.status_code in (400, 401, 404):
        raise unauthorized()
    if r.status_code == 403:
        raise HTTPException(403, "Acesso negado pelo Keyrock.")
    if r.status_code != 200:
        raise HTTPException(503 if r.status_code == 429 or r.status_code >= 500 else 502, "Falha na consulta ao Keyrock.")
    body = json_object(r)
    if body.get("app_id") != client:
        raise unauthorized()
    if not isinstance(body.get("id"), str) or not body["id"] or not isinstance(body.get("username"), str):
        raise HTTPException(502, "Identidade invalida retornada pelo Keyrock.")
    roles = body.get("roles")
    if not isinstance(roles, list) or any(not isinstance(role, dict) or not isinstance(role.get("name"), str) for role in roles):
        raise HTTPException(502, "Papeis invalidos retornados pelo Keyrock.")
    return body


def cleanup():
    now = time.monotonic()
    for key in list(PENDING):
        if PENDING[key][0] <= now:
            del PENDING[key]
    for key in list(SESSIONS):
        if SESSIONS[key]["expires"] <= now:
            del SESSIONS[key]


def browser_session(request):
    with LOCK:
        cleanup()
        sid = request.cookies.get(SESSION_COOKIE)
        return SESSIONS.get(sid)


def credentials(request: Request, bearer: HTTPAuthorizationCredentials | None = Depends(BEARER)):
    if request.headers.get("authorization") is not None:
        if bearer is None or not bearer.credentials:
            raise unauthorized()
        return bearer.credentials, None
    session = browser_session(request)
    if not session:
        raise unauthorized()
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        csrf = request.headers.get("x-csrf-token", "")
        if not secrets.compare_digest(csrf.encode(), session["csrf"].encode()):
            raise HTTPException(403, "Token CSRF ausente ou invalido.")
    return session["token"], session


def require_permission(request: Request, auth=Depends(credentials)):
    token, _ = auth
    identity = lookup(token)
    decision = lookup(token, request.method, request.url.path)
    if decision["id"] != identity["id"]:
        raise unauthorized()
    if decision.get("authorization_decision") != "Permit":
        raise HTTPException(403, "Permissao insuficiente para este recurso.")
    return identity


def public_identity(identity):
    return {"id": identity["id"], "username": identity["username"], "roles": [r["name"] for r in identity["roles"]]}


def no_store(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def revoke(tokens):
    _, client, secret, _ = settings()
    ok = True
    for kind in ("refresh_token", "access_token"):
        token = tokens.get(kind)
        if not token:
            continue
        try:
            r = upstream("POST", "/oauth2/revoke", auth=(client, secret), data={"token": token, "token_type_hint": kind})
            ok = ok and r.status_code == 200
        except HTTPException:
            ok = False
    return ok


@router.get("/login")
def login(destination: str = "frontend"):
    if destination not in LOGIN_DESTINATIONS:
        raise HTTPException(400, "Destino de login invalido.")
    _, client, _, redirect = settings()
    state = secrets.token_urlsafe(32)
    with LOCK:
        cleanup()
        if len(PENDING) >= MAX_ENTRIES:
            raise HTTPException(503, "Muitas autenticacoes pendentes.")
        PENDING[state] = (time.monotonic() + STATE_TTL, destination)
    # Keep the authorization page and app on the same browser host so logout
    # can expire Keyrock's localhost cookies. Ports do not scope cookies.
    url = "http://localhost:3005/oauth2/authorize?" + urlencode({"response_type": "code", "client_id": client, "redirect_uri": redirect, "state": state})
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(STATE_COOKIE, state, max_age=STATE_TTL, httponly=True, samesite="lax", secure=False, path="/auth/callback")
    return no_store(response)


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    cookie = request.cookies.get(STATE_COOKIE, "")
    if not state or not secrets.compare_digest(state.encode(), cookie.encode()):
        raise HTTPException(400, "Estado OAuth invalido.")
    with LOCK:
        cleanup()
        pending = PENDING.pop(state, None)
        if pending is None:
            raise HTTPException(400, "Estado OAuth expirado ou ja utilizado.")
    if error or not code:
        raise HTTPException(400, "Autorizacao OAuth nao concluida.")
    _, client, secret, redirect = settings()
    r = upstream("POST", "/oauth2/token", auth=(client, secret), data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect})
    if r.status_code != 200:
        raise HTTPException(503 if r.status_code >= 500 or r.status_code == 429 else 401, "Troca do codigo OAuth falhou.")
    tokens = json_object(r)
    token = tokens.get("access_token")
    if not isinstance(token, str) or not token:
        raise HTTPException(502, "Token ausente na resposta do Keyrock.")
    try:
        lookup(token)
        ttl = min(SESSION_TTL, int(tokens.get("expires_in", 600)))
        if ttl <= 0:
            raise unauthorized()
        sid = secrets.token_urlsafe(32)
        with LOCK:
            cleanup()
            previous = SESSIONS.pop(request.cookies.get(SESSION_COOKIE), None)
            if len(SESSIONS) >= MAX_ENTRIES:
                raise HTTPException(503, "Limite de sessoes locais atingido.")
            SESSIONS[sid] = {"token": token, "refresh_token": tokens.get("refresh_token"), "csrf": secrets.token_urlsafe(32), "expires": time.monotonic() + ttl}
        if previous:
            revoke({"access_token": previous["token"], "refresh_token": previous.get("refresh_token")})
    except (TypeError, ValueError):
        revoke(tokens)
        raise HTTPException(502, "Validade do token invalida.") from None
    except HTTPException:
        revoke(tokens)
        raise
    response = RedirectResponse(LOGIN_DESTINATIONS[pending[1]], status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/auth/callback")
    response.set_cookie(SESSION_COOKIE, sid, max_age=ttl, httponly=True, secure=False, samesite="lax", path="/")
    return no_store(response)


@router.get("/me")
def me(auth=Depends(credentials)):
    token, session = auth
    result = public_identity(lookup(token))
    if session:
        result["csrf_token"] = session["csrf"]
    return no_store(JSONResponse(result))


@router.post("/logout")
def logout(request: Request, auth=Depends(credentials)):
    token, session = auth
    if session:
        with LOCK:
            SESSIONS.pop(request.cookies.get(SESSION_COOKIE), None)
    ok = revoke({"access_token": token, "refresh_token": session.get("refresh_token") if session else None})
    response = JSONResponse({"session_closed": True, "revocation_confirmed": ok})
    response.delete_cookie(SESSION_COOKIE, path="/")
    if session:
        for cookie in KEYROCK_WEB_COOKIES:
            # Keyrock 8.4 stores its signed web session in these cookies.
            response.delete_cookie(cookie, path="/", httponly=True)
    return no_store(response)
