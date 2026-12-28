"""
seminar_core — sdílené bezpečné jádro seminárních her (FastAPI + WebSocket).

Soubor je ve všech hrách identický. Mapování na OWASP Top 10:2025:

A01 Broken Access Control      lektorský panel vyžaduje ADMIN_TOKEN; hráčská identita je vázaná
                               na náhodný session token (nelze převzít cizí jméno); kontrola
                               Origin u WebSocketů (Cross-Site WebSocket Hijacking).
A02 Security Misconfiguration  bezpečnostní hlavičky (CSP bez inline skriptů, X-Frame-Options,
                               nosniff, Referrer-Policy, Permissions-Policy, HSTS za HTTPS),
                               vypnuté /docs a /openapi.json, žádné ladicí výpisy klientům.
A03 Software Supply Chain      připnuté verze závislostí, Chart.js vendorovaný lokálně (žádné CDN).
A04 Cryptographic Failures     tokeny ze `secrets`, porovnání v konstantním čase, HSTS.
A05 Injection                  validace všech vstupů (kód místnosti, jména, čísla – konečná a
                               v mezích), data do stránky jen přes textContent / esc().
A06 Insecure Design            limity: počet místností, hráčů, velikost a frekvence zpráv,
                               automatický úklid neaktivních místností.
A07 Authentication Failures    token lektora se posílá v první zprávě (ne v URL → nekončí v logu),
                               omezení neúspěšných pokusů na IP adresu, minimální délka tokenu.
A08 Software/Data Integrity    server je jediný zdroj pravdy; klient jen posílá rozhodnutí,
                               všechny výpočty a skóre počítá server.
A09 Logging & Alerting         auditní log přihlášení lektora, neúspěšných pokusů, akcí lektora
                               a odmítnutých zpráv (bez tokenů a osobních dat navíc).
A10 Exceptional Conditions     každá zpráva v try/except, bezpečné selhání (fail closed),
                               obecné chybové hlášky, úklid spojení ve `finally`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import secrets
import time
import unicodedata
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("seminar")
audit = logging.getLogger("seminar.audit")

BASE_DIR = Path(__file__).resolve().parent

# ---------------------------------------------------------------- konfigurace
MAX_ROOMS = int(os.environ.get("MAX_ROOMS", "50"))
MAX_PLAYERS_PER_ROOM = int(os.environ.get("MAX_PLAYERS_PER_ROOM", "80"))
MAX_ADMINS_PER_ROOM = 4
MAX_MSG_BYTES = 4096
MSG_RATE = 15            # zpráv za sekundu (token bucket)
MSG_BURST = 30
ROOM_IDLE_TIMEOUT = int(os.environ.get("ROOM_IDLE_TIMEOUT", str(6 * 3600)))
AUTH_TIMEOUT = 10        # s na první (join/auth) zprávu
AUTH_MAX_FAILS = 5       # neúspěšných pokusů o token lektora...
AUTH_WINDOW = 600        # ...za 10 minut z jedné IP
ROOM_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,15}$")
NAME_MAX = 24


def _load_admin_token() -> str:
    tok = os.environ.get("ADMIN_TOKEN", "")
    if len(tok) >= 12:
        return tok
    tok = secrets.token_urlsafe(12)
    # Bez nastaveného tokenu se vygeneruje jednorázový a vypíše JEN do konzole serveru
    # (vhodné pro lokální běh). V produkci nastavte ADMIN_TOKEN (min. 12 znaků).
    print(f"\n[seminar] ADMIN_TOKEN není nastaven (nebo je kratší než 12 znaků). "
          f"Dočasný token lektora: {tok}\n", flush=True)
    log.warning("ADMIN_TOKEN not configured – generated a temporary token (printed to console only)")
    return tok


ADMIN_TOKEN = _load_admin_token()
ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()}


# ---------------------------------------------------------------- validace
class BadInput(ValueError):
    """Chyba vstupu – její text je bezpečné ukázat uživateli."""


def valid_room(room: str) -> Optional[str]:
    if not isinstance(room, str):
        return None
    room = room.strip().upper()
    return room if ROOM_RE.fullmatch(room) else None


def clean_name(name: Any) -> str:
    if not isinstance(name, str):
        raise BadInput("Zadej jméno.")
    name = unicodedata.normalize("NFC", name)
    # povolená písmena (vč. diakritiky), číslice, mezera, tečka, pomlčka, podtržítko
    name = "".join(ch for ch in name if ch.isalnum() or ch in " .-_")
    name = re.sub(r"\s+", " ", name).strip()[:NAME_MAX]
    if len(name) < 2:
        raise BadInput("Jméno musí mít aspoň 2 znaky (písmena, číslice, mezera, . - _).")
    return name


def num(data: dict, key: str, lo: float, hi: float, *, integer: bool = False, label: str = "") -> float:
    """Bezpečné načtení čísla: musí být konečné a v mezích, jinak BadInput."""
    raw = data.get(key)
    if isinstance(raw, bool):
        raise BadInput(f"{label or key}: neplatná hodnota.")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise BadInput(f"{label or key}: zadej číslo.")
    if not math.isfinite(val) or val < lo or val > hi:
        raise BadInput(f"{label or key}: povolený rozsah je {lo:g}–{hi:g}.")
    if integer:
        if val != int(val):
            raise BadInput(f"{label or key}: zadej celé číslo.")
        return int(val)
    return val


def choice(data: dict, key: str, options: List[str], label: str = "") -> str:
    val = data.get(key)
    if val not in options:
        raise BadInput(f"{label or key}: neplatná volba.")
    return val


# ---------------------------------------------------------------- herní rozhraní
class BaseGame:
    """Hra implementuje stav a pravidla. Nic neposílá sama – vrací zprávy, které core rozešle."""

    title = "Hra"
    tick_interval: Optional[float] = None  # pokud je nastaveno, core volá tick()

    def __init__(self, room: str):
        self.room = room
        self.players: Dict[str, dict] = {}

    # --- hráči
    def add_player(self, name: str) -> None:
        raise NotImplementedError

    # --- akce; vrací volitelný text oznámení pro všechny (nebo None)
    def player_action(self, name: str, action: str, data: dict) -> Optional[str]:
        raise BadInput("Neznámá akce.")

    def admin_action(self, action: str, data: dict) -> Optional[str]:
        raise BadInput("Neznámá akce.")

    # --- pohledy
    def view_for_player(self, name: str) -> dict:
        raise NotImplementedError

    def view_for_admin(self) -> dict:
        raise NotImplementedError

    def tick(self) -> bool:
        """Vrací True, pokud se stav změnil a je třeba rozeslat."""
        return False


class Room:
    def __init__(self, room_id: str, game: BaseGame):
        self.id = room_id
        self.game = game
        self.lock = asyncio.Lock()
        self.players: Dict[str, WebSocket] = {}
        self.sessions: Dict[str, str] = {}       # jméno -> session token
        self.admins: List[WebSocket] = []
        self.last_active = time.time()

    def touch(self):
        self.last_active = time.time()


class _Bucket:
    def __init__(self):
        self.tokens = float(MSG_BURST)
        self.t = time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.tokens = min(MSG_BURST, self.tokens + (now - self.t) * MSG_RATE)
        self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


# ---------------------------------------------------------------- HTTP vrstva
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            resp = await call_next(request)
        except Exception:  # A10: žádné stack trace ven
            log.exception("Unhandled error on %s", request.url.path)
            resp = PlainTextResponse("Interní chyba serveru.", status_code=500)
        h = resp.headers
        h["Content-Security-Policy"] = CSP
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/static/"):
            h.setdefault("Cache-Control", "public, max-age=3600")
        else:
            h["Cache-Control"] = "no-store"
        return resp


def _client_ip(ws_or_req) -> str:
    # Za reverzní proxy (Render, nginx) důvěřujeme jen prvnímu X-Forwarded-For, pokud je zapnuto.
    if os.environ.get("TRUST_PROXY") == "1":
        xff = ws_or_req.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return ws_or_req.client.host if ws_or_req.client else "?"


def _origin_ok(ws: WebSocket) -> bool:
    origin = (ws.headers.get("origin") or "").rstrip("/")
    if not origin:
        return False
    if origin in ALLOWED_ORIGINS:
        return True
    host = ws.headers.get("host", "")
    return origin in (f"http://{host}", f"https://{host}")


def create_app(game_factory: Callable[[str], BaseGame], title: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(housekeeping())
        try:
            yield
        finally:
            task.cancel()

    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(SecurityHeaders)
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    rooms: Dict[str, Room] = {}
    auth_fails: Dict[str, deque] = defaultdict(deque)
    app.state.rooms = rooms

    page = lambda f: FileResponse(BASE_DIR / "static" / f, media_type="text/html")

    @app.get("/")
    async def landing():
        return page("landing.html")

    @app.get("/play/{room_id}")
    async def play(room_id: str):
        if not valid_room(room_id):
            return PlainTextResponse("Neplatný kód semináře.", status_code=400)
        return page("player.html")

    @app.get("/admin/{room_id}")
    async def admin(room_id: str):
        if not valid_room(room_id):
            return PlainTextResponse("Neplatný kód semináře.", status_code=400)
        return page("admin.html")

    @app.get("/favicon.ico")
    async def favicon():
        return FileResponse(BASE_DIR / "static" / "favicon.svg", media_type="image/svg+xml")

    @app.get("/healthz")
    async def healthz():
        return JSONResponse({"ok": True})

    # ---- pomocné funkce
    def get_room(room_id: str, create: bool) -> Optional[Room]:
        r = rooms.get(room_id)
        if r is None and create:
            if len(rooms) >= MAX_ROOMS:
                return None
            r = rooms[room_id] = Room(room_id, game_factory(room_id))
        return r

    async def safe_send(ws: WebSocket, msg: dict):
        try:
            await ws.send_json(msg)
        except Exception:
            pass

    async def broadcast(room: Room, notice: Optional[str] = None, kind: str = "info"):
        for name, ws in list(room.players.items()):
            try:
                view = room.game.view_for_player(name)
            except Exception:
                log.exception("view_for_player failed")
                continue
            msg = {"type": "state", "state": view}
            if notice:
                msg["notice"] = {"text": notice, "kind": kind}
            await safe_send(ws, msg)
        try:
            aview = room.game.view_for_admin()
        except Exception:
            log.exception("view_for_admin failed")
            aview = {}
        for ws in list(room.admins):
            msg = {"type": "state", "state": aview}
            if notice:
                msg["notice"] = {"text": notice, "kind": kind}
            await safe_send(ws, msg)

    async def first_message(ws: WebSocket) -> Optional[dict]:
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT)
        except Exception:
            return None
        if len(raw.encode()) > MAX_MSG_BYTES:
            return None
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    async def message_loop(ws: WebSocket, room: Room, handler):
        bucket = _Bucket()
        while True:
            raw = await ws.receive_text()
            if len(raw.encode()) > MAX_MSG_BYTES:
                audit.warning("room=%s oversized message dropped", room.id)
                await safe_send(ws, {"type": "error", "msg": "Zpráva je příliš velká."})
                continue
            if not bucket.take():
                await safe_send(ws, {"type": "error", "msg": "Příliš mnoho požadavků, zpomal."})
                continue
            try:
                data = json.loads(raw)
                if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                    raise BadInput("Neplatná zpráva.")
                async with room.lock:
                    room.touch()
                    notice = handler(data["action"][:40], data)
                await broadcast(room, notice)
            except BadInput as e:
                await safe_send(ws, {"type": "error", "msg": str(e)})
            except json.JSONDecodeError:
                await safe_send(ws, {"type": "error", "msg": "Neplatná zpráva."})
            except WebSocketDisconnect:
                raise
            except Exception:
                log.exception("room=%s handler error", room.id)
                await safe_send(ws, {"type": "error", "msg": "Akci se nepodařilo provést."})

    async def reject(ws: WebSocket, msg: str, code: int = 4400):
        await safe_send(ws, {"type": "fatal", "msg": msg})
        try:
            await ws.close(code=code)
        except Exception:
            pass

    # ---- hráč
    @app.websocket("/ws/player/{room_id}")
    async def player_ws(ws: WebSocket, room_id: str):
        if not _origin_ok(ws):
            audit.warning("player ws rejected: bad origin %r", ws.headers.get("origin"))
            await ws.close(code=4403)
            return
        await ws.accept()
        rid = valid_room(room_id)
        if not rid:
            return await reject(ws, "Neplatný kód semináře.")
        data = await first_message(ws)
        if not data or data.get("action") != "join":
            return await reject(ws, "Chybí přihlášení do hry.")
        try:
            name = clean_name(data.get("name"))
        except BadInput as e:
            return await reject(ws, str(e))
        room = get_room(rid, create=True)
        if room is None:
            return await reject(ws, "Server je plný, zkus to později.", 4429)
        session = data.get("session") if isinstance(data.get("session"), str) else ""
        async with room.lock:
            known = room.sessions.get(name)
            if known is not None and not secrets.compare_digest(known, session[:64]):
                return await reject(ws, "Toto jméno už ve hře někdo používá. Zvol jiné.", 4409)
            if known is None:
                if len(room.sessions) >= MAX_PLAYERS_PER_ROOM:
                    return await reject(ws, "Místnost je plná.", 4429)
                try:
                    room.game.add_player(name)
                except BadInput as e:
                    return await reject(ws, str(e))
                known = room.sessions[name] = secrets.token_urlsafe(24)
            old = room.players.get(name)
            room.players[name] = ws
            room.touch()
        if old is not None and old is not ws:
            await reject(old, "Připojil(a) ses z jiného okna – toto spojení bylo ukončeno.", 4001)
        await safe_send(ws, {"type": "welcome", "name": name, "session": known, "room": rid, "title": room.game.title})
        await broadcast(room)
        try:
            await message_loop(ws, room, lambda a, d: room.game.player_action(name, a, d))
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("player ws error")
        finally:
            if room.players.get(name) is ws:
                room.players.pop(name, None)

    # ---- lektor
    @app.websocket("/ws/admin/{room_id}")
    async def admin_ws(ws: WebSocket, room_id: str):
        if not _origin_ok(ws):
            audit.warning("admin ws rejected: bad origin %r", ws.headers.get("origin"))
            await ws.close(code=4403)
            return
        await ws.accept()
        ip = _client_ip(ws)
        rid = valid_room(room_id)
        if not rid:
            return await reject(ws, "Neplatný kód semináře.")
        fails = auth_fails[ip]
        now = time.time()
        while fails and now - fails[0] > AUTH_WINDOW:
            fails.popleft()
        if len(fails) >= AUTH_MAX_FAILS:
            audit.warning("admin auth locked out ip=%s room=%s", ip, rid)
            return await reject(ws, "Příliš mnoho neúspěšných pokusů. Zkus to za 10 minut.", 4429)
        data = await first_message(ws)
        token = data.get("token") if data and data.get("action") == "auth" else None
        if not isinstance(token, str) or not secrets.compare_digest(token.encode()[:256], ADMIN_TOKEN.encode()):
            fails.append(now)
            audit.warning("admin auth FAILED ip=%s room=%s", ip, rid)
            await asyncio.sleep(1.0)  # zpomalení hádání
            return await reject(ws, "Neplatný token lektora.", 4401)
        fails.clear()
        room = get_room(rid, create=True)
        if room is None:
            return await reject(ws, "Server je plný, zkus to později.", 4429)
        if len(room.admins) >= MAX_ADMINS_PER_ROOM:
            return await reject(ws, "Panel lektora je otevřen příliš mnohokrát.", 4429)
        room.admins.append(ws)
        audit.info("admin login ip=%s room=%s", ip, rid)
        await safe_send(ws, {"type": "welcome", "room": rid, "title": room.game.title})
        await broadcast(room)

        def handle(action, d):
            audit.info("admin action room=%s action=%s", rid, action)
            return room.game.admin_action(action, d)

        try:
            await message_loop(ws, room, handle)
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("admin ws error")
        finally:
            if ws in room.admins:
                room.admins.remove(ws)

    # ---- úklid a tikání
    async def housekeeping():
        last_sweep = time.time()
        while True:
            await asyncio.sleep(1)
            try:
                for room in list(rooms.values()):
                    if room.game.tick_interval:
                        async with room.lock:
                            changed = room.game.tick()
                        if changed:
                            await broadcast(room)
                if time.time() - last_sweep > 300:
                    last_sweep = time.time()
                    for rid, room in list(rooms.items()):
                        if time.time() - room.last_active > ROOM_IDLE_TIMEOUT and not room.players and not room.admins:
                            rooms.pop(rid, None)
                            log.info("room %s removed after inactivity", rid)
            except Exception:
                log.exception("housekeeping error")

    return app
