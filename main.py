"""Tržní aréna — oboustranná aukce, rovnováha, daně a regulace cen (Mikroekonomie 1)."""
from __future__ import annotations

import os
import random
from typing import Dict, List, Optional

from seminar_core import BadInput, BaseGame, choice, create_app, num

NO_CEILING = 10**6

QUESTIONS = [
    {"q": "Proč se ceny obchodů s koly přibližují rovnovážné ceně, i když nikdo nezná celou nabídku a poptávku?", "o": ["Náhodou", "Neviditelná ruka: kupující i prodávající hledají lepší obchody a nevýhodné ceny mizí", "Protože ji určí lektor", "Protože všichni mají stejné hodnoty"], "c": 1,
     "e": "To je výsledek experimentů Vernona Smithe: i decentralizovaný trh s malým počtem obchodníků rychle konverguje k rovnováze."},
    {"q": "Kdo by v efektivním trhu NEMĚL obchodovat?", "o": ["Nikdo, obchodovat by měli všichni", "Kupující s ochotou platit pod rovnovážnou cenou a prodávající s náklady nad ní", "Jen prodávající", "Jen ti s nejvyšší hodnotou"], "c": 1,
     "e": "Tito tzv. extramarginální obchodníci by spolu vytvořili ztrátový obchod. Efektivní trh realizuje jen obchody, kde WTP ≥ MC."},
    {"q": "Kdo nese daň uvalenou na obchod?", "o": ["Vždy jen prodávající", "Obě strany; víc ta méně elastická, bez ohledu na to, kdo daň odvádí", "Vždy jen kupující", "Stát"], "c": 1,
     "e": "Daňová incidence závisí na elasticitách, ne na tom, kdo daň formálně platí. Daň navíc snižuje počet obchodů, a tak vzniká ztráta mrtvé váhy."},
    {"q": "Co způsobí závazný cenový strop pod rovnovážnou cenou?", "o": ["Přebytek zboží", "Nedostatek: méně prodávajících ochotných prodat, než kupujících", "Nic", "Vyšší ceny"], "c": 1,
     "e": "Prodávající s náklady nad stropem vypadnou. Obchodů je méně a vzniká ztráta mrtvé váhy, kupující mohou soutěžit frontami nebo známostmi."},
    {"q": "Co měří efektivita trhu v této hře?", "o": ["Počet obchodů", "Podíl realizovaných zisků z obchodu na maximu, které trh mohl vytvořit", "Průměrnou cenu", "Zisk lektora"], "c": 1,
     "e": "Efektivita = skutečný součet (WTP − MC) všech obchodů / maximální možný součet. Daně, regulace a nešikovné párování ji snižují."},
    {"q": "Poptávka vzroste (každý kupující je ochoten platit o 15 Kč víc). Co se stane?", "o": ["Cena i množství klesnou", "Rovnovážná cena i množství vzrostou", "Cena vzroste, množství klesne", "Nic"], "c": 1,
     "e": "Posun poptávky doprava při rostoucí nabídce zvyšuje cenu i obchodované množství."},
]


def _r(x, d=1):
    return round(float(x), d)


class MarketGame(BaseGame):
    title = "Tržní aréna"

    def __init__(self, room):
        super().__init__(room)
        self.reset()

    def reset(self):
        self.players = {}
        self.round = 0
        self.max_rounds = 6
        self.phase = "lobby"
        self.tax = 0.0
        self.floor = 0.0
        self.ceiling = NO_CEILING
        self.demand_shift = 0
        self.supply_shift = 0
        self.bids: List[dict] = []
        self.asks: List[dict] = []
        self.round_trades: List[dict] = []
        self.history: List[dict] = []
        self.last = None

    # ---- hráči
    def add_player(self, name):
        buyers = sum(1 for p in self.players.values() if p["role"] == "buyer")
        role = "buyer" if buyers <= len(self.players) - buyers else "seller"
        base = random.randint(30, 100) if role == "buyer" else random.randint(10, 70)
        self.players[name] = {"name": name, "role": role, "base": base, "total": 0.0, "traded": False, "last": None,
                              "answers": {}, "understanding": 0, "round_profit": 0.0}

    def value(self, p):
        return p["base"] + (self.demand_shift if p["role"] == "buyer" else self.supply_shift)

    # ---- rovnováha (konvence: obchodní cena = střed, daň se dělí po polovině)
    def equilibrium(self, tax=None, floor=None, ceiling=None):
        tax = self.tax if tax is None else tax
        floor = self.floor if floor is None else floor
        ceiling = self.ceiling if ceiling is None else ceiling
        B = sorted((self.value(p) for p in self.players.values() if p["role"] == "buyer"), reverse=True)
        S = sorted(self.value(p) for p in self.players.values() if p["role"] == "seller")
        q = 0
        for i in range(min(len(B), len(S))):
            if B[i] >= S[i] + tax:
                q = i + 1
            else:
                break
        if not q:
            return {"price": 0, "q": 0, "gft": 0}
        p_free = (B[q - 1] + S[q - 1]) / 2
        if ceiling < p_free:
            q = sum(1 for i in range(q) if S[i] + tax / 2 <= ceiling); price = ceiling if q else 0
        elif floor > p_free:
            q = sum(1 for i in range(q) if B[i] - tax / 2 >= floor); price = floor if q else 0
        else:
            price = p_free
        gft = sum(B[i] - S[i] for i in range(q))
        return {"price": _r(price), "q": q, "gft": _r(gft)}

    def max_gft(self):
        return self.equilibrium(tax=0, floor=0, ceiling=NO_CEILING)["gft"]

    # ---- obchodování
    def _match(self) -> List[dict]:
        out = []
        self.bids.sort(key=lambda b: -b["price"])
        self.asks.sort(key=lambda a: a["price"])
        for b in list(self.bids):
            buyer = self.players.get(b["name"])
            if not buyer or buyer["traded"]:
                continue
            for a in list(self.asks):
                seller = self.players.get(a["name"])
                if not seller or seller["traded"]:
                    continue
                if b["price"] < a["price"] + self.tax:
                    continue
                tp = min(max((b["price"] + a["price"]) / 2, self.floor), self.ceiling)
                if tp - self.tax / 2 < a["price"] or tp + self.tax / 2 > b["price"]:
                    continue
                bp = self.value(buyer) - tp - self.tax / 2
                sp = tp - self.value(seller) - self.tax / 2
                for pl, pr in ((buyer, bp), (seller, sp)):
                    pl["traded"] = True
                    pl["round_profit"] = _r(pr)
                    pl["total"] = _r(pl["total"] + pr)
                t = {"buyer": buyer["name"], "seller": seller["name"], "price": _r(tp), "gft": self.value(buyer) - self.value(seller), "n": len(self.round_trades) + 1}
                self.round_trades.append(t); out.append(t)
                self.bids.remove(b); self.asks.remove(a)
                break
        return out

    def player_action(self, name, action, data) -> Optional[str]:
        pl = self.players[name]
        if action == "order":
            if self.phase != "trading":
                raise BadInput("Obchodování teď neběží.")
            if pl["traded"]:
                raise BadInput("V tomto kole už jsi obchodoval(a).")
            price = num(data, "price", 1, 10000, label="Cena")
            v = self.value(pl)
            if pl["role"] == "buyer" and price > v:
                raise BadInput(f"Nemůžeš nabídnout víc, než je tvá ochota platit ({v} Kč).")
            if pl["role"] == "seller" and price < v:
                raise BadInput(f"Nemůžeš prodávat pod svými náklady ({v} Kč).")
            book = self.bids if pl["role"] == "buyer" else self.asks
            book[:] = [o for o in book if o["name"] != name]
            book.append({"name": name, "price": price})
            trades = self._match()
            if trades:
                return "Obchod: " + ", ".join(f"{t['price']:g} Kč" for t in trades)
            return None
        if action == "cancel":
            self.bids[:] = [o for o in self.bids if o["name"] != name]
            self.asks[:] = [o for o in self.asks if o["name"] != name]
            return None
        if action == "answer":
            if self.phase not in ("results", "final"):
                raise BadInput("Otázka je dostupná po vyhodnocení kola.")
            if str(self.round) in pl["answers"]:
                raise BadInput("Už jsi odpověděl(a).")
            opt = num(data, "option", 0, 3, integer=True, label="Odpověď")
            ok = opt == QUESTIONS[(self.round - 1) % len(QUESTIONS)]["c"]
            pl["answers"][str(self.round)] = {"choice": opt, "ok": ok}
            pl["understanding"] += int(ok)
            return None
        raise BadInput("Neznámá akce.")

    def _feedback(self, p, eq):
        v, out = self.value(p), []
        buyer = p["role"] == "buyer"
        inside = (v >= eq["price"]) if buyer else (v <= eq["price"])
        if p["traded"]:
            out.append(("ok", f"Obchodoval(a) jsi se ziskem {p['round_profit']:g} Kč."))
        elif inside and eq["q"]:
            out.append(("warn", f"Při rovnovážné ceně {eq['price']:g} Kč by se ti obchod vyplatil ({'ochota' if buyer else 'náklady'} {v} Kč), ale neobchodoval(a) jsi. Zkus být příště ochotnější ke kompromisu."))
        else:
            out.append(("info", f"Tvoje {'ochota platit' if buyer else 'náklady'} {v} Kč {'je pod' if buyer else 'jsou nad'} rovnovážnou cenou {eq['price']:g} Kč. Neobchodovat je pro tebe i pro efektivitu trhu správně."))
        return [{"kind": k, "text": t} for k, t in out]

    def admin_action(self, action, data) -> Optional[str]:
        if action == "start_round":
            if self.phase == "trading":
                raise BadInput("Kolo už běží.")
            if self.round >= self.max_rounds:
                raise BadInput("Všechna kola jsou odehrána.")
            self.round += 1
            self.phase = "trading"
            self.bids, self.asks, self.round_trades = [], [], []
            for p in self.players.values():
                p["traded"] = False; p["round_profit"] = 0.0
            return f"Kolo {self.round}: obchodujte!"
        if action == "end_round":
            if self.phase != "trading":
                raise BadInput("Žádné kolo neběží.")
            eq, mx = self.equilibrium(), self.max_gft()
            gft = sum(t["gft"] for t in self.round_trades)
            for p in self.players.values():
                p["last"] = {"traded": p["traded"], "profit": p["round_profit"], "value": self.value(p), "role": p["role"], "feedback": self._feedback(p, eq)}
            prices = [t["price"] for t in self.round_trades]
            self.last = {"round": self.round, "trades": len(prices), "avg_price": _r(sum(prices) / len(prices)) if prices else 0, "prices": prices,
                         "eq": eq, "efficiency": _r(100 * gft / mx) if mx else 0, "tax": self.tax, "floor": self.floor,
                         "ceiling": self.ceiling if self.ceiling < NO_CEILING else 0, "dshift": self.demand_shift, "sshift": self.supply_shift}
            self.history.append(self.last)
            self.bids, self.asks = [], []
            self.phase = "final" if self.round >= self.max_rounds else "results"
            return f"Kolo {self.round} vyhodnoceno: {len(prices)} obchodů, efektivita {self.last['efficiency']:g} %."
        if action == "policy":
            if self.phase == "trading":
                raise BadInput("Zásahy měň mezi koly, ať je kolo srovnatelné.")
            key = choice(data, "key", ["tax", "floor", "ceiling", "demand_shift", "supply_shift", "rounds"], "Zásah")
            lim = {"tax": (-30, 60), "floor": (0, 500), "ceiling": (0, 500), "demand_shift": (-40, 40), "supply_shift": (-40, 40), "rounds": (1, 30)}[key]
            val = num(data, "value", *lim, integer=key == "rounds", label="Hodnota")
            if key == "rounds":
                self.max_rounds = max(val, self.round); return f"Počet kol: {self.max_rounds}."
            if key == "ceiling":
                val = NO_CEILING if val == 0 else val
                if val < self.floor:
                    raise BadInput("Strop nemůže být pod podlahou.")
            if key == "floor" and val > self.ceiling:
                raise BadInput("Podlaha nemůže být nad stropem.")
            setattr(self, key, val)
            labels = {"tax": f"daň {val:g} Kč/obchod" if val >= 0 else f"dotace {-val:g} Kč/obchod", "floor": f"cenová podlaha {val:g} Kč",
                      "ceiling": "cenový strop zrušen" if val >= NO_CEILING else f"cenový strop {val:g} Kč", "demand_shift": f"posun poptávky {val:+g} Kč",
                      "supply_shift": f"posun nákladů {val:+g} Kč"}
            return "Tržní šok: " + labels[key]
        if action == "reset":
            self.reset()
            return "Hra byla resetována."
        raise BadInput("Neznámá akce.")

    # ---- pohledy
    def _book(self):
        bb = max((b["price"] for b in self.bids), default=None)
        ba = min((a["price"] for a in self.asks), default=None)
        return {"best_bid": bb, "best_ask": ba, "bids": len(self.bids), "asks": len(self.asks)}

    def _policy(self):
        return {"tax": self.tax, "floor": self.floor, "ceiling": self.ceiling if self.ceiling < NO_CEILING else 0,
                "demand_shift": self.demand_shift, "supply_shift": self.supply_shift}

    def _board(self):
        rows = sorted(self.players.values(), key=lambda p: p["total"], reverse=True)
        return [{"name": p["name"], "total": p["total"], "role": p["role"]} for p in rows[:15]]

    def view_for_player(self, name):
        pl = self.players.get(name)
        reveal = self.phase in ("results", "final")
        mine = None
        if pl:
            book = self.bids if pl["role"] == "buyer" else self.asks
            mine = next((o["price"] for o in book if o["name"] == name), None)
        q = None
        if reveal and self.round:
            qq = QUESTIONS[(self.round - 1) % len(QUESTIONS)]
            a = pl["answers"].get(str(self.round)) if pl else None
            q = {"q": qq["q"], "o": qq["o"], "answered": a is not None}
            if a:
                q.update({"choice": a["choice"], "correct": qq["c"], "explain": qq["e"]})
        return {"phase": self.phase, "round": self.round, "max_rounds": self.max_rounds, "policy": self._policy(), "book": self._book(),
                "me": {"role": pl["role"], "value": self.value(pl), "total": pl["total"], "traded": pl["traded"], "order": mine,
                       "round_profit": pl["round_profit"], "understanding": pl["understanding"], "last": pl["last"] if reveal else None} if pl else None,
                "trades": [t["price"] for t in self.round_trades[-12:]], "last": self.last if reveal else None,
                "question": q, "board": self._board(),
                "history": [{"round": h["round"], "avg": h["avg_price"], "eq": h["eq"]["price"], "eff": h["efficiency"]} for h in self.history] if reveal else []}

    def view_for_admin(self):
        B = sorted((self.value(p) for p in self.players.values() if p["role"] == "buyer"), reverse=True)
        S = sorted(self.value(p) for p in self.players.values() if p["role"] == "seller")
        return {"phase": self.phase, "round": self.round, "max_rounds": self.max_rounds, "policy": self._policy(), "book": self._book(),
                "players": len(self.players), "buyers": len(B), "sellers": len(S), "eq": self.equilibrium(), "max_gft": self.max_gft(),
                "curve_b": B, "curve_s": S, "trades": [t["price"] for t in self.round_trades], "last": self.last, "board": self._board(),
                "quiz": {"answered": sum(1 for p in self.players.values() if str(self.round) in p["answers"]),
                         "correct": sum(1 for p in self.players.values() if p["answers"].get(str(self.round), {}).get("ok"))},
                "history": [{"round": h["round"], "avg": h["avg_price"], "eq": h["eq"]["price"], "eff": h["efficiency"], "trades": h["trades"], "eq_q": h["eq"]["q"],
                             "tax": h["tax"], "floor": h["floor"], "ceiling": h["ceiling"]} for h in self.history]}


app = create_app(MarketGame, "Tržní aréna")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
