"""策を使う仮の軍師。広く、遠くが見えない戦場のためのもの。

前半は作戦ごとの役割で動き（伏せる、罠を張る、誘い出す、回り込む、高みを取る）、
敵が策にかかるか、待つ時間が尽きたら、RuleStrategist と同じ考え方の総攻めに移る。
"""
import json
import random

from .rule import RuleStrategist, _d

SCHEMES = {
    "lure": "誘い込み",      # 囮が敵を引き出し、街道わきの伏兵と罠で討つ
    "raid": "裏道からの奇襲",  # 本隊が橋で敵を引きつけ、騎馬が浅瀬から敵本陣へ回る
    "height": "高地の構え",    # 高みを先に取り、登ってくる敵を射すくめる
    "press": "正面からの押し",  # 策を弄さず、敵の支度が整う前に押す
}


class SchemeStrategist(RuleStrategist):
    scale = 1.7
    patience = 12  # このターンを過ぎても敵が来なければ、待つのをやめる

    def decide(self, view):
        rng = random.Random(f"{view['seed']}:{view['side']}:{view['turn']}:scheme")
        memo = json.loads(view["memo"]) if view["memo"] else self._plan(view, rng)
        base = super().decide({**view, "memo": json.dumps(memo["base"]) if memo.get("base") else ""})
        memo["base"] = json.loads(base["memo"])
        orders = {o["unit"]: o for o in base["orders"]}
        mine = {u["id"]: u for u in view["units"] if u["can_order"]}
        foes = [u for u in view["units"] if not u["mine"] and u["state"] != "routed"]
        name = SCHEMES[memo["scheme"]]
        if memo["phase"] == "prepare" and self._sprung(view, memo, mine, foes):
            memo["phase"] = "strike"
        if memo["phase"] == "prepare":
            for uid, role in memo["roles"].items():
                u = mine.get(uid)
                if u and u["morale"] > 26:
                    o = self._act(view, memo, u, role, foes)
                    if o:
                        orders[uid] = {"unit": uid, **o}
            plan = f"{name}。{memo['say']}"
        else:
            for uid, role in memo["roles"].items():  # 回り込む隊は、総攻めに移っても敵本陣を目指し続ける
                u = mine.get(uid)
                if u and role["job"] == "raid" and u["morale"] > 26 and not any(_d(u["pos"], e["pos"]) <= 2 for e in foes):
                    o = self._act(view, memo, u, role, foes)
                    if o:
                        orders[uid] = {"unit": uid, **o}
            plan = f"{name}から総攻めへ。敵を討ち、本陣を目指す"
        return {"plan": plan, "memo": json.dumps(memo, ensure_ascii=False), "orders": list(orders.values())}

    # ---- 開戦前の計画 ----
    def _plan(self, view, rng):
        hq, goal = view["my_hq"], view["enemy_hq"]
        mine = [u for u in view["units"] if u["can_order"]]
        spears, horses, bows = ([u["id"] for u in mine if u["arm"] == a] for a in ("spear", "cavalry", "bow"))
        rng.shuffle(spears)
        rng.shuffle(horses)
        own = [m for m in view["landmarks"] if _d(m["pos"], hq) < _d(m["pos"], goal)]
        bridge = next(m for m in view["landmarks"] if m["id"] == "center_bridge")
        fords = sorted((m for m in view["landmarks"] if m["kind"] == "crossing" and m is not bridge), key=lambda m: _d(m["pos"], hq))
        wood = min((m for m in own if m["kind"] == "forest"), key=lambda m: _d(m["pos"], bridge["pos"]))
        hill = min((m for m in own if m["kind"] == "hill"), key=lambda m: _d(m["pos"], wood["pos"]))
        village = min((m for m in own if m["kind"] == "village"), key=lambda m: _d(m["pos"], hq))
        scheme = self._choose(view, rng)
        roles, hide = {}, self._hides(view, wood["pos"], bridge["pos"])
        gate = self._road_near(view, bridge["pos"], hq, 4)  # 橋を渡った敵が踏む街道

        def give(ids, job, spot, say):
            for i in ids:
                roles[i] = {"job": job, "spot": list(spot), "say": say}
        if scheme == "lure":
            give(spears[:1], "trap", gate, f"{bridge['name']}のたもとに罠を張る")
            give(spears[1:], "hide", hide[0], f"{wood['name']}に伏せて敵を待つ")
            give(horses[:1], "bait", bridge["pos"], f"{bridge['name']}へ出て敵を誘い出す")
            give(horses[1:], "hide", hide[1], f"{wood['name']}に伏せて敵を待つ")
            give(bows, "hide", hide[2], f"{wood['name']}から射かける")
            say = f"囮で敵を{bridge['name']}の先へ誘い、{wood['name']}の伏兵で討つ"
        elif scheme == "raid":
            ford = rng.choice(fords)
            give(horses[:1], "raid", ford["pos"], f"{ford['name']}を渡り、敵本陣の裏へ回る")
            give(horses[1:], "hide", hide[2], f"{wood['name']}に伏せて橋を見張る")
            give(spears[:1], "trap", gate, f"{bridge['name']}のたもとに罠を張る")
            give(spears[1:], "hide", hide[0], f"{wood['name']}に伏せて橋を見張る")
            give(bows, "hide", hide[1], f"{wood['name']}から橋を射る")
            say = f"本隊が{bridge['name']}で敵を止めるあいだに、騎馬が{ford['name']}から回り込む"
        elif scheme == "height":
            give(bows, "hold", hill["pos"], f"{hill['name']}の上に陣取る")
            give(spears[:1], "trap", gate, "敵の通り道に罠を張る")
            give(spears[1:], "hide", hide[0], f"{wood['name']}に伏せて{hill['name']}を守る")
            give(horses, "hold", village["pos"], f"{village['name']}に控え、敵の側面をうかがう")
            say = f"{hill['name']}と{wood['name']}を固め、寄せてくる敵を討つ"
        else:
            say = f"敵の支度が整う前に{bridge['name']}を越える"
        return {"scheme": scheme, "phase": "strike" if scheme == "press" else "prepare", "roles": roles, "say": say,
                "wood": wood["pos"], "bridge": bridge["pos"],
                "gate2": self._road_near(view, bridge["pos"], hq, 7)}

    def _choose(self, view, rng):
        return rng.choice(sorted(SCHEMES))

    @staticmethod
    def _cells(view, near, reach, kind):
        for y, row in enumerate(view["map"]):
            for x, ch in enumerate(row):
                if _d((x, y), near) <= reach and view["legend"][ch] == kind:
                    yield [x, y]

    def _hides(self, view, wood, bridge):
        """街道に近く、敵の来る橋に近い森のマスを選ぶ。"""
        roads = list(self._cells(view, bridge, 9, "road"))
        cells = sorted(self._cells(view, wood, 4, "forest"),
                       key=lambda c: (min(_d(c, r) for r in roads) * 2 + _d(c, bridge), _d(c, view["my_hq"]), c))
        out = []
        for c in cells:  # 一つの災いで全滅しないよう、少し離して伏せる
            if all(_d(c, o) >= 2 for o in out):
                out.append(c)
        return out[:3]

    def _road_near(self, view, bridge, hq, far):
        roads = [c for c in self._cells(view, bridge, far + 1, "road") if _d(c, hq) < _d(bridge, hq)]
        return min(roads, key=lambda c: (abs(_d(c, bridge) - far), _d(c, hq), c))

    # ---- 役割ごとの動き ----
    def _sprung(self, view, memo, mine, foes):
        """策を仕掛ける時か。伏せた隊の間近に敵が来た、罠が働いた、本陣が危ない、待つ時間が尽きた、のどれか。"""
        if view["turn"] >= self.patience:
            return True
        hiders = [mine[i]["pos"] for i, r in memo["roles"].items() if r["job"] in ("hide", "hold") and i in mine
                  and mine[i]["pos"] == r["spot"]]
        if any(_d(e["pos"], h) <= 2 for e in foes for h in hiders) or any(_d(e["pos"], view["my_hq"]) <= 6 for e in foes):
            return True
        last = view["history"][-1]["events"] if view["history"] else []
        ours = [u["name"] for u in mine.values()]
        return any("罠にかかり" in t and not any(t.startswith(n) for n in ours) for t in last)

    def _act(self, view, memo, u, role, foes):
        near = min(foes, key=lambda e: _d(u["pos"], e["pos"])) if foes else None
        gap = _d(u["pos"], near["pos"]) if near else 99
        spot, job, say = role["spot"], role["job"], role["say"]
        go = {"action": "move", "target": spot, "aim": say}
        if job == "raid":
            if role.get("over") or _d(u["pos"], spot) <= 1:
                if not role.get("over") and view["turn"] < 8 and not any(_d(e["pos"], memo["bridge"]) <= 4 for e in foes) and gap > 3:
                    return {"action": "defend", "aim": "敵が橋に気を取られるのを待つ"}
                role["over"] = True
                return {"action": "move", "target": view["enemy_hq"], "aim": "手薄な敵本陣を裏から突く"}
            return go
        if job == "bait":
            if gap <= 5 or role.get("seen"):
                role["seen"] = True
                back = [round((memo["wood"][k] + view["my_hq"][k]) / 2) for k in (0, 1)]
                if gap > 6 and _d(u["pos"], back) <= 2:
                    return {"action": "defend", "aim": "踏みとどまり、敵をさらに引きつける"}
                return {"action": "retreat", "target": back, "aim": "逃げると見せて、敵を伏兵の前へ誘う"}
            return go if u["pos"] != spot else {"action": "defend", "aim": say}
        if gap <= 1:
            return None  # もう組み合っているなら、ふつうに戦う
        made = view["traps_made"][u["id"]]
        if job == "trap" and made == 1 and made < view["field"]["traps_per_unit"]:
            spot = memo["gate2"]
            go = {"action": "move", "target": spot, "aim": "街道に二つ目の罠を張る"}
        elif job == "trap" and made:
            job, spot = "hide", self._hides(view, memo["wood"], memo["bridge"])[-1]
            say = "罠のそばの森に退いて伏せる"
            go = {"action": "move", "target": spot, "aim": say}
        if _d(u["pos"], spot) == 0:
            return {"action": {"trap": "trap", "hide": "ambush", "hold": "defend"}[job], "aim": say}
        if any(v["mine"] and v["pos"] == spot for v in view["units"]) and _d(u["pos"], spot) <= 1:
            return {"action": "defend", "aim": say}
        return go
