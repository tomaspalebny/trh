import os
os.environ.setdefault("ADMIN_TOKEN", "test-token-123456")
import main

def mk(bvals, svals):
    g = main.MarketGame("X")
    for i, v in enumerate(bvals):
        g.players[f"b{i}"] = {"name": f"b{i}", "role": "buyer", "base": v, "total": 0.0, "traded": False, "last": None, "answers": {}, "understanding": 0, "round_profit": 0.0}
    for i, v in enumerate(svals):
        g.players[f"s{i}"] = {"name": f"s{i}", "role": "seller", "base": v, "total": 0.0, "traded": False, "last": None, "answers": {}, "understanding": 0, "round_profit": 0.0}
    return g

def test_equilibrium_and_efficiency():
    g = mk([100, 80, 60, 40], [20, 30, 50, 70])
    eq = g.equilibrium(); assert eq["q"] == 3 and eq["price"] == 55 and eq["gft"] == 140
    g.admin_action("start_round", {})
    g.player_action("b0", "order", {"price": 60}); g.player_action("s0", "order", {"price": 50})
    assert g.round_trades and g.round_trades[0]["price"] == 55
    g.admin_action("end_round", {})
    assert g.last["efficiency"] == round(100 * 80 / 140, 1)

def test_limits_enforced():
    g = mk([50], [30]); g.admin_action("start_round", {})
    for bad in ({"price": 60}, {"price": "inf"}):
        try: g.player_action("b0", "order", bad); assert False
        except main.BadInput: pass

def test_tax_reduces_quantity():
    g = mk([100, 80, 60, 40], [20, 30, 50, 70])
    g.tax = 20; assert g.equilibrium()["q"] == 2

def test_ceiling():
    g = mk([100, 80, 60, 40], [20, 30, 50, 70])
    g.ceiling = 40; e = g.equilibrium(); assert e["price"] == 40 and e["q"] == 2
