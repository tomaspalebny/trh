"""Testy Tržní Arény — deadlock fix, matching, rovnováha, auth, validace.

Spouštění: python -m pytest test_main.py -v (nebo python test_main.py)
"""
import asyncio
import math
import os
import sys

os.environ.setdefault("ADMIN_TOKEN", "testtoken123")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import main


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


# ---------- sanitize_name ----------

def test_sanitize_name_czech():
    assert main.sanitize_name("Tomáš") == "Tomáš"
    assert main.sanitize_name("Alžběta") == "Alžběta"
    assert main.sanitize_name("Jiří") == "Jiří"

def test_sanitize_name_xss():
    # HTML/JS obsah se escapuje nebo odstraní
    out = main.sanitize_name("<script>alert(1)</script>")
    assert "<" not in out and ">" not in out, "žádné HTML závorky nesmí zůstat"

def test_sanitize_name_empty():
    assert main.sanitize_name("") == "Anonym"
    assert main.sanitize_name(None) == "Anonym"


# ---------- validate_room_id ----------

def test_validate_room_id():
    assert main.validate_room_id("S01")
    assert not main.validate_room_id('";alert(1);//')
    assert not main.validate_room_id("")


# ---------- Deadlock fix: try_match mimo game.lock ----------

def test_try_match_no_deadlock():
    """Původní kód volal try_match() uvnitř async with game.lock -> trvalý
    deadlock (asyncio.Lock není reentrantní). Simulujeme handler vzorem z
    player_ws: lock pro úpravu bidů, try_match VENKU. S timeoutem 2s."""
    game = main.GameState("T1")
    run(game.add_player("Alice"))  # buyer (první hráč)
    run(game.add_player("Bob"))    # seller
    game.phase = "trading"
    game.round = 1

    async def scenario():
        # vzor z player_ws handleru: lock pro úpravu bidů/offerů,
        # try_match VENKU (jinak deadlock – asyncio.Lock není reentrantní)
        async with game.lock:
            game.bids.append({"player": "Alice", "price": 80, "matched": False})
            game.offers.append({"player": "Bob", "price": 30, "matched": False})
        matched = await asyncio.wait_for(game.try_match(), timeout=2)
        return matched

    matched = run(scenario())
    assert matched, "obchod měl proběhnout (WTP 80 > MC)"
    assert game.players["Alice"]["traded_this_round"]
    assert game.players["Bob"]["traded_this_round"]


# ---------- Matching: daň ----------

def test_tax_split():
    game = main.GameState("T2")
    # donutíme role/WTP/MC explicitně přes players dict
    run(game.add_player("B1"))
    run(game.add_player("S1"))
    game.players["B1"].update(role="buyer", wtp=100)
    game.players["S1"].update(role="seller", mc=20)
    game.phase = "trading"
    game.round = 1
    game.tax = 20

    async def scenario():
        async with game.lock:
            game.bids.append({"player": "B1", "price": 90, "matched": False})
            game.offers.append({"player": "S1", "price": 30, "matched": False})
        return await game.try_match()

    matched = run(scenario())
    assert matched, "s daní 20 musí WTP>=MC+tax projít (100 >= 20+20)"
    tp = matched[0]["price"]
    # střední cena = (90+30)/2 = 60
    assert abs(tp - 60) < 0.11
    # buyer profit = 100 - 60 - 10 = 30
    assert abs(game.players["B1"]["profit"] - 30) < 0.11
    # seller profit = 60 - 20 - 10 = 30
    assert abs(game.players["S1"]["profit"] - 30) < 0.11

def test_tax_blocks_impossible_trade():
    game = main.GameState("T3")
    run(game.add_player("B1"))
    run(game.add_player("S1"))
    game.players["B1"].update(role="buyer", wtp=40)
    game.players["S1"].update(role="seller", mc=30)
    game.phase = "trading"
    game.round = 1
    game.tax = 20  # 40 < 30+20 -> nesmí dojít k obchodu

    async def scenario():
        async with game.lock:
            game.bids.append({"player": "B1", "price": 40, "matched": False})
            game.offers.append({"player": "S1", "price": 30, "matched": False})
        return await game.try_match()

    matched = run(scenario())
    assert not matched


# ---------- Matching: cenový strop / podlaha ----------

def test_ceiling_clamps_price():
    """Bid nad stropem se NEzamítne – výsledná cena se seřízne na strop,
    pokud je obchod i tak přijatelný (bid platí tp+tax/2 <= bid)."""
    game = main.GameState("T4")
    run(game.add_player("B1"))
    run(game.add_player("S1"))
    game.players["B1"].update(role="buyer", wtp=100)
    game.players["S1"].update(role="seller", mc=20)
    game.phase = "trading"
    game.round = 1
    game.price_ceiling = 50  # (80+30)/2 = 55 > 50 -> seřízne na 50

    async def scenario():
        async with game.lock:
            game.bids.append({"player": "B1", "price": 80, "matched": False})
            game.offers.append({"player": "S1", "price": 30, "matched": False})
        return await game.try_match()

    matched = run(scenario())
    assert matched, "obchod musí proběhnout (50 >= MC 30, 50 <= WTP 100)"
    assert abs(matched[0]["price"] - 50) < 0.11, "cena musí být seříznuta na strop 50"

def test_floor_lifts_price():
    game = main.GameState("T5")
    run(game.add_player("B1"))
    run(game.add_player("S1"))
    game.players["B1"].update(role="buyer", wtp=100)
    game.players["S1"].update(role="seller", mc=20)
    game.phase = "trading"
    game.round = 1
    game.price_floor = 45  # (80+30)/2 = 55 > 45 -> beze změny
    # a podlaha nad střední cenou:
    game.price_floor = 60

    async def scenario():
        async with game.lock:
            game.bids.append({"player": "B1", "price": 80, "matched": False})
            game.offers.append({"player": "S1", "price": 30, "matched": False})
        return await game.try_match()

    matched = run(scenario())
    assert matched, "obchod musí proběhnout (60 <= WTP 80)"
    assert abs(matched[0]["price"] - 60) < 0.11, "cena musí být zdvihnuta na podlahu 60"


# ---------- Rovnováha ----------

def _setup_equil_game(buyers_wtp, sellers_mc, tax=0, floor=0, ceiling=999):
    game = main.GameState("EQ")
    game.players = {}
    for i, wtp in enumerate(buyers_wtp):
        game.players[f"B{i}"] = {"name": f"B{i}", "role": "buyer", "wtp": wtp, "mc": None,
                                 "profit": 0, "traded_this_round": False}
    for i, mc in enumerate(sellers_mc):
        game.players[f"S{i}"] = {"name": f"S{i}", "role": "seller", "wtp": None, "mc": mc,
                                 "profit": 0, "traded_this_round": False}
    game.tax = tax
    game.price_floor = floor
    game.price_ceiling = ceiling
    game._calc_equilibrium()
    return game

def test_equilibrium_free_market():
    # buyers 100, 80; sellers 20, 40 -> qty 2, P* = (80+40)/2 = 60
    g = _setup_equil_game([100, 80], [20, 40])
    assert g.equilibrium_qty == 2
    assert abs(g.equilibrium_price - 60) < 0.01

def test_equilibrium_tax_consistency():
    # konvence: P* = střední cena marginálního páru (bez +tax) -> shodná
    # s trade_price konvencí, graf může konvergovat
    g = _setup_equil_game([100, 80], [20, 40], tax=30)
    # párovatelné páry: 100>=20+30 ano, 80>=40+30 ano -> qty 2
    assert g.equilibrium_qty == 2
    assert abs(g.equilibrium_price - 60) < 0.01, "P* = střední cena bez +tax (konzistentní s trade_price)"

def test_equilibrium_ceiling_binds():
    # volný trh P*=60; strop 50 -> P*=50, Q klesne na páry s MC+tax/2<=50
    g = _setup_equil_game([100, 80], [20, 40], ceiling=50)
    assert abs(g.equilibrium_price - 50) < 0.01
    assert g.equilibrium_qty == 2  # 20+0<=50, 40+0<=50
    # tvrdý strop: 35 -> jen MC=20 prodává
    g2 = _setup_equil_game([100, 80], [20, 40], ceiling=35)
    assert g2.equilibrium_qty == 1
    assert abs(g2.equilibrium_price - 35) < 0.01

def test_equilibrium_floor_binds():
    # volný trh P*=60; podlaha 70 -> P*=70, Q klesne na kupující s WTP>=70
    g = _setup_equil_game([100, 80], [20, 40], floor=70)
    assert abs(g.equilibrium_price - 70) < 0.01
    assert g.equilibrium_qty == 2  # oba WTP >= 70
    g2 = _setup_equil_game([100, 80], [20, 40], floor=90)
    assert g2.equilibrium_qty == 1  # jen WTP=100
    assert abs(g2.equilibrium_price - 90) < 0.01


# ---------- reset() nemění lock ----------

def test_reset_keeps_lock():
    game = main.GameState("T6")
    lock_before = game.lock
    run(game.add_player("X"))
    game.reset()
    assert game.lock is lock_before, "reset() nesmí přepsat asyncio.Lock"
    assert "X" not in game.players


# ---------- NaN validace (vzorec z handleru) ----------

def test_nan_price_rejected():
    price = float("nan")
    # vzor validace z player_ws
    assert not (math.isfinite(price) and 0 < price <= 10000)
    inf = float("inf")
    assert not (math.isfinite(inf) and 0 < inf <= 10000)


# ---------- HTTP routes: XSS validace room_id ----------

from fastapi.testclient import TestClient

def test_http_room_id_xss_blocked():
    client = TestClient(main.app)
    r = client.get('/play/";alert(1);//')
    assert r.status_code == 400
    r = client.get('/admin/";alert(1);//')
    assert r.status_code == 400
    r = client.get("/play/OKROOM1")
    assert r.status_code == 200
    assert '";alert' not in r.text

def test_admin_ws_requires_token():
    client = TestClient(main.app)
    with client.websocket_connect("/ws/admin/ROOMX?token=wrong") as ws:
        # server pošle error a zavře s 4403
        msg = ws.receive_json()
        assert msg["type"] == "error"

def test_admin_ws_valid_token():
    client = TestClient(main.app)
    with client.websocket_connect("/ws/admin/ROOMY?token=testtoken123") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "state"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as e:
                failures += 1
                print(f"FAIL {name}: {e}")
    print(f"\n{'ALL OK' if not failures else f'{failures} FAILURES'}")
    sys.exit(1 if failures else 0)
