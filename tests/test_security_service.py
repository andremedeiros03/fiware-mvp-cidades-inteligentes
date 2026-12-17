"""Testes locais sem rede, usando a mesma dependencia aplicada na API."""
from unittest.mock import Mock
from urllib.parse import urlsplit, parse_qs
import pytest
import requests
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from backend.services import security_service as sec


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setenv("KEYROCK_URL", "http://localhost:3005")
    monkeypatch.setenv("KEYROCK_CLIENT_ID", "test-app")
    monkeypatch.setenv("KEYROCK_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("KEYROCK_REDIRECT_URI", "http://localhost:8000/auth/callback")
    monkeypatch.setattr(sec, "PENDING", {})
    monkeypatch.setattr(sec, "SESSIONS", {})
    app = FastAPI()
    app.include_router(sec.router)
    @app.get("/traffic/current", dependencies=[Depends(sec.require_permission)])
    def traffic():
        return {"ok": True}
    @app.get("/admin/diagnostics", dependencies=[Depends(sec.require_permission)])
    def diagnostics():
        return {"ok": True}
    @app.post("/agent/chat", dependencies=[Depends(sec.require_permission)])
    def chat():
        return {"ok": True}
    return TestClient(app, base_url="http://localhost:8000")


def reply(code=200, body=None):
    r = Mock(status_code=code)
    r.json.return_value = body
    return r


def identity(decision=None, app="test-app", user="id1"):
    d = {"app_id": app, "id": user, "username": "cidadao", "roles": [{"name": "citizen"}]}
    if decision is not None:
        d["authorization_decision"] = decision
    return d


AUTH = {"Authorization": "Bearer token-test"}


def test_missing_token(local, monkeypatch):
    upstream = Mock()
    monkeypatch.setattr(sec.requests, "request", upstream)
    assert local.get("/traffic/current").status_code == 401
    upstream.assert_not_called()


@pytest.mark.parametrize("decision,status", [("Permit",200),("Deny",403),(None,403),("Unknown",403)])
def test_decision(local, monkeypatch, decision, status):
    upstream = Mock(side_effect=[reply(body=identity()), reply(body=identity(decision))])
    monkeypatch.setattr(sec.requests, "request", upstream)
    assert local.get("/traffic/current?x=1", headers=AUTH).status_code == status
    assert upstream.call_args.kwargs["params"] == {"access_token":"token-test", "app_id":"test-app", "action":"GET", "resource":"/traffic/current"}


@pytest.mark.parametrize("code,status", [(401,401),(404,401),(403,403),(503,503),(429,503),(302,502)])
def test_upstream_status(local, monkeypatch, code, status):
    monkeypatch.setattr(sec.requests, "request", Mock(return_value=reply(code)))
    assert local.get("/traffic/current", headers=AUTH).status_code == status


def test_wrong_app(local, monkeypatch):
    monkeypatch.setattr(sec.requests, "request", Mock(return_value=reply(body=identity(app="other"))))
    assert local.get("/traffic/current", headers=AUTH).status_code == 401


def test_wrong_identity(local, monkeypatch):
    monkeypatch.setattr(sec.requests, "request", Mock(side_effect=[reply(body=identity()),reply(body=identity("Permit",user="id2"))]))
    assert local.get("/traffic/current", headers=AUTH).status_code == 401


def test_timeout(local, monkeypatch):
    monkeypatch.setattr(sec.requests, "request", Mock(side_effect=requests.Timeout("secret-token")))
    r=local.get("/traffic/current", headers=AUTH)
    assert r.status_code == 503 and "secret-token" not in r.text


def test_bad_json(local, monkeypatch):
    r=reply(); r.json.side_effect=ValueError()
    monkeypatch.setattr(sec.requests,"request",Mock(return_value=r))
    assert local.get("/traffic/current",headers=AUTH).status_code == 502


@pytest.mark.parametrize("destination,redirect", [
    (None, "http://localhost:5173/"),
    ("grafana", "http://localhost:3000/d/natal-reposicao"),
])
def test_oauth_session(local, monkeypatch, destination, redirect):
    upstream=Mock(side_effect=[reply(body={"access_token":"private-token","refresh_token":"private-refresh","expires_in":600}), reply(body=identity()), reply(body=identity()), reply(body=identity()), reply(body=identity("Permit")),reply(),reply()])
    monkeypatch.setattr(sec.requests,"request",upstream)
    login=local.get("/auth/login", params={"destination": destination} if destination else {}, follow_redirects=False)
    state=parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    assert "HttpOnly" in login.headers["set-cookie"]
    assert local.get("/auth/callback",params={"state":"wrong","code":"code"}).status_code==400
    callback=local.get("/auth/callback",params={"state":state,"code":"code"},follow_redirects=False)
    assert callback.status_code==303
    assert callback.headers["location"] == redirect
    assert "private-token" not in str(callback.headers)
    me=local.get("/auth/me").json()
    assert me["username"]=="cidadao" and "private-token" not in str(me)
    assert local.post("/agent/chat").status_code==403
    csrf={"X-CSRF-Token":me["csrf_token"]}
    assert local.post("/agent/chat",headers=csrf).status_code==200
    local.cookies.set("session", "keyrock-web-session", domain="localhost.local", path="/")
    local.cookies.set("session.sig", "signature", domain="localhost.local", path="/")
    denied = local.post("/auth/logout")
    assert denied.status_code == 403
    assert "session" in local.cookies and "session.sig" in local.cookies
    logout = local.post("/auth/logout", headers=csrf)
    assert logout.json()["revocation_confirmed"] is True
    assert all(cookie not in local.cookies for cookie in ("session", "session.sig", sec.SESSION_COOKIE))
    assert local.get("/auth/me").status_code==401
    assert local.get("/auth/callback",params={"state":state,"code":"code"}).status_code==400


def test_login_rejects_external_destination(local):
    response = local.get("/auth/login", params={"destination": "https://example.org"})
    assert response.status_code == 400
    assert not sec.PENDING


@pytest.mark.parametrize("origin,status", [("http://localhost:3000", 200), ("http://localhost:3001", 400)])
def test_grafana_preflight(origin, status):
    from backend.main import app
    response = TestClient(app).options("/routes/compare", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-csrf-token",
    })
    assert response.status_code == status
    assert response.headers.get("access-control-allow-origin") == (origin if status == 200 else None)


def test_real_api_guards():
    from backend.main import app
    from fastapi.routing import APIRoute
    expected={"/traffic/current","/traffic/history","/analytics/current","/analytics/history","/analytics/hourly","/analytics/daily","/analytics/best-period","/analytics/weekday-weekend","/routes/compare","/agent/chat","/admin/diagnostics"}
    guarded={r.path for r in app.routes if isinstance(r,APIRoute) and any(d.dependency is sec.require_permission for d in r.dependencies)}
    # FastAPI pode representar routers incluidos como objetos intermediarios;
    # os 11 endpoints protegidos sao declarados diretamente em main.py.
    assert expected <= guarded
    client=TestClient(app)
    assert client.get("/health").status_code==200
    for path in expected:
        if path in ("/routes/compare","/agent/chat"):
            response=client.post(path,json={})
        else:
            response=client.get(path)
        assert response.status_code==401, (path,response.status_code)


@pytest.mark.parametrize("role,decision,status", [
    ("citizen", "Deny", 403),
    ("citizen", "Permit", 403),
    ("traffic_manager", "Permit", 200),
    ("traffic_manager", "Deny", 403),
])
def test_diagnostics_requires_manager_and_permit(local, monkeypatch, role, decision, status):
    from backend.main import app
    user = identity()
    user["roles"] = [{"name": role}]
    upstream = Mock(side_effect=[reply(body=user), reply(body={**user, "authorization_decision": decision})])
    monkeypatch.setattr(sec.requests, "request", upstream)
    assert TestClient(app).get("/admin/diagnostics", headers=AUTH).status_code == status
