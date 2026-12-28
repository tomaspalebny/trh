"""Bezpečnostní testy společného jádra (OWASP Top 10:2025). Spouští se v každé hře: pytest -q"""
import os
os.environ.setdefault("ADMIN_TOKEN", "test-token-123456")

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main

ORIGIN = {"origin": "http://testserver"}
TOKEN = os.environ["ADMIN_TOKEN"]


@pytest.fixture()
def client():
    with TestClient(main.app) as c:
        yield c


def test_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200
    h = r.headers
    assert "script-src 'self'" in h["content-security-policy"] and "unsafe-inline" not in h["content-security-policy"]
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"


def test_no_docs(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_invalid_room_rejected(client):
    assert client.get("/play/<script>").status_code in (400, 404)
    assert client.get("/admin/a%22onload%3D").status_code == 400


def test_no_inline_scripts_in_pages():
    import pathlib, re
    for f in pathlib.Path(main.__file__).parent.joinpath("static").glob("*.html"):
        html = f.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), f"inline script in {f.name}"
        assert not re.search(r"\son[a-z]+\s*=", html), f"inline handler in {f.name}"
        assert "style=" not in html, f"inline style in {f.name}"
        assert "http://" not in html and "https://" not in html, f"external resource in {f.name}"


def test_ws_requires_origin(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/player/S01") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/player/S01", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_admin_requires_token(client):
    with client.websocket_connect("/ws/admin/S01", headers=ORIGIN) as ws:
        ws.send_json({"action": "auth", "token": "wrong"})
        msg = ws.receive_json()
        assert msg["type"] == "fatal"


def test_admin_lockout(client):
    hdr = dict(ORIGIN)
    for _ in range(5):
        with client.websocket_connect("/ws/admin/LOCK", headers=hdr) as ws:
            ws.send_json({"action": "auth", "token": "nope"})
            ws.receive_json()
    with client.websocket_connect("/ws/admin/LOCK", headers=hdr) as ws:
        msg = ws.receive_json()
        assert msg["type"] == "fatal" and "pokus" in msg["msg"]


def join(client, room, name, session=""):
    ws = client.websocket_connect(f"/ws/player/{room}", headers=ORIGIN)
    w = ws.__enter__()
    w.send_json({"action": "join", "name": name, "session": session})
    return ws, w, w.receive_json()


def test_name_hijack_prevented(client):
    ctx, w, welcome = join(client, "HIJ", "Alice")
    assert welcome["type"] == "welcome" and len(welcome["session"]) >= 24
    ctx2, w2, msg = join(client, "HIJ", "Alice", session="guess")
    assert msg["type"] == "fatal"
    ctx2.__exit__(None, None, None)
    ctx3, w3, msg3 = join(client, "HIJ", "Alice", session=welcome["session"])
    assert msg3["type"] == "welcome"
    ctx3.__exit__(None, None, None)
    ctx.__exit__(None, None, None)


def test_name_sanitized(client):
    ctx, w, welcome = join(client, "SAN", "<img src=x onerror=alert(1)>")
    assert welcome["type"] == "welcome"
    assert "<" not in welcome["name"] and ">" not in welcome["name"] and "=" not in welcome["name"]
    ctx.__exit__(None, None, None)


def test_bad_messages_do_not_crash(client):
    ctx, w, _ = join(client, "BAD", "Bob")
    w.receive_json()  # state
    w.send_text("not json")
    assert w.receive_json()["type"] == "error"
    w.send_text("x" * 10000)
    assert w.receive_json()["type"] == "error"
    w.send_json({"action": "neexistuje"})
    assert w.receive_json()["type"] == "error"
    w.send_json(["list"])
    assert w.receive_json()["type"] == "error"
    ctx.__exit__(None, None, None)


def test_num_validation():
    from seminar_core import num, BadInput
    for bad in ("nan", "inf", "-inf", None, "abc", True, 1e12):
        with pytest.raises(BadInput):
            num({"v": bad}, "v", 0, 1000)
    assert num({"v": "12.5"}, "v", 0, 100) == 12.5
