"""十隊を組に分けて動かす仮の軍師。広い戦場と計略（挑発・見せ旗・火計・伏兵・罠）のためのもの。

朝の軍議で策と組分けを決め、各隊に役目（job）と持ち場（spot）を割り当てる。
  ambush 森に伏せる（組の一隊は先に罠を張る） / bait 囮になって敵を挑発し、伏兵の前へ退く
  show   見せ旗を立てて大軍に見せ、そばの森に隠れる / hold 要地を守る
  strike 渡り場を越えて敵本陣へ攻める / wing 遠い渡り場から大回りし、夜も進む
敵と組み合ったあとの戦い方は RuleStrategist に任せる。
"""
import json
import random

from .campaign import COUNCIL, DECISIVE_DAY, CampaignStrategist
from .rule import RuleStrategist, _d

PLANS = {"lure": "誘い込み", "raid": "大回りの奇襲", "wall": "高地の構え", "wedge": "一筋突破", "final": "決戦"}
NEAR = {"ambush": 2, "show": 2, "hold": 3, "bait": 1, "strike": 5, "wing": 2}  # この距離まで敵が来たら戦う


class GrandStrategist(RuleStrategist):
    scale = 1.5

    def decide(self, view):
        memo = json.loads(view["memo"]) if view["memo"] else {}
        rng = random.Random(f"{view['seed']}:{view['side']}:{view['turn']}:grand")
        mine = [u for u in view["units"] if u["can_order"]]
        foes = [u for u in view["units"] if not u["mine"] and u["state"] != "routed"]
        hour, day = view["hour"], view["day"]
        span = 2 if memo.get("plan") in ("raid", "lure") or memo.get("day") == 1 else 1
        if not memo or hour == COUNCIL and (day - memo["day"] >= span or day >= DECISIVE_DAY and memo["plan"] != "final"):
            memo = self._council(view, mine, memo, random.Random(f"{view['seed']}:{view['side']}:{day}:council"))
        base = super().decide({**view, "memo": json.dumps({"plan": "center", "way": {}, "passed": []})})
        base = {o["unit"]: o for o in base["orders"]}
        night = hour >= 18 or hour < COUNCIL
        final = memo["plan"] == "final"
        late = day > memo["day"] and hour >= 12 and not night  # 待っても敵が来なければ、昼過ぎに打って出る
        raiders = CampaignStrategist._raiders(memo, mine) if night and memo["night"] and day > 1 else []
        orders = []
        for u in mine:
            job, x, y = memo["jobs"].get(u["id"]) or ["strike", *self._spot(view, "center_bridge")]
            near = min((_d(u["pos"], e["pos"]) for e in foes), default=99)
            danger = any(_d(e["pos"], view["my_hq"]) <= 6 for e in foes) and _d(u["pos"], view["my_hq"]) <= 12
            o = base.get(u["id"])
            fights = o and o["action"] in ("attack", "support", "retreat")
            rest = CampaignStrategist._must_rest(memo, u, 88 if final else 70)
            if late and job in ("ambush", "show", "hold") and near > 3 and memo["plan"] != "wall":
                job = "strike"
            if u["pos"] == view["enemy_hq"]:
                pass
            elif u["id"] in raiders and (n := CampaignStrategist._night(view, u, foes)):
                o = n
            elif rest and not danger:
                o = CampaignStrategist._rest(view, u, near, "退いて兵を立て直す")
            elif danger and fights:
                pass
            elif p := self._plot(view, memo, u, job, foes, mine, rng):
                o = p
            elif near <= NEAR[job] and fights:
                pass
            elif night and job not in ("wing", "ambush", "show") and day > 1:
                o = CampaignStrategist._rest(view, u, near, "夜に備えて兵を休ませる")
            else:
                o = self._work(view, memo, u, job, [x, y], near)
            orders.append({**o, "unit": u["id"]})
        name = PLANS[memo["plan"]]
        plan = f"{name}。{memo['say']}"
        if night and raiders:
            plan = "夜襲。闇にまぎれて敵の陣を突く"
        elif late and memo["plan"] in ("lure", "raid"):
            plan = f"{name}。待つのをやめ、伏せた隊も打って出る"
        return {"plan": plan, "memo": json.dumps(memo, ensure_ascii=False, separators=(",", ":")), "orders": orders}

    # ---- 朝の軍議 ----
    def _council(self, view, mine, old, rng):
        day, ratio = view["day"], CampaignStrategist._ratio(view)
        if day >= DECISIVE_DAY or day >= 3 and ratio >= 1.35:
            plan = "final"
        else:
            w = {"lure": 3, "raid": 3, "wall": 2, "wedge": 2}
            if ratio > 1.15:
                w.update(wedge=4, wall=1)
            elif ratio < 0.87:
                w.update(wall=4, wedge=1)
            if old.get("plan") in w:
                w[old["plan"]] *= 0.4
            keys = sorted(w)
            plan = rng.choices(keys, [w[k] for k in keys])[0]
        by = {a: sorted((u for u in mine if u["arm"] == a), key=lambda u: rng.random()) for a in ("spear", "cavalry", "bow")}
        clever = sorted((u for u in mine if u["arm"] != "bow"), key=lambda u: -u["wit"])
        lane, other = rng.sample(["north_bridge", "center_bridge", "south_bridge"], 2)
        jobs, used = {}, set()

        def take(arm, n):
            out = [u["id"] for u in by[arm] if u["id"] not in used][:n]
            used.update(out)
            return out

        def give(ids, job, spot):
            for k, i in enumerate(ids):
                jobs[i] = [job, *(spot[k % len(spot)] if isinstance(spot[0], list) else spot)]
        name = {m["id"]: m["name"] for m in view["landmarks"]}
        if plan == "lure":
            bait = [u["id"] for u in clever[:1]]
            used.update(bait)
            give(bait, "bait", self._spot(view, lane))
            give(take("spear", 2) + take("bow", 2) + take("cavalry", 1), "ambush", self._hides(view, lane, 5))
            rest = take("spear", 1) + take("cavalry", 1)
            give(rest, "show", self._hides(view, other, 2))
            say = f"囮が{name[lane]}から敵を引き出し、岸の伏兵で討つ。{name[other]}には見せ旗を立てる"
        elif plan == "raid":
            far = rng.choice(["far_north_ford", "far_south_ford"])
            give(take("cavalry", 3), "wing", self._spot(view, far))
            give(take("spear", 2) + take("bow", 1), "show", self._hides(view, lane, 3))
            give(take("spear", 1) + take("bow", 1), "ambush", self._hides(view, other, 2))
            say = f"{name[lane]}に大軍と見せかけ、騎馬が{name[far]}から大回りして敵の背後を突く"
        elif plan == "wall":
            hills = sorted((m for m in view["landmarks"] if m["kind"] == "hill" and _d(m["pos"], view["my_hq"]) < _d(m["pos"], view["enemy_hq"])),
                           key=lambda m: _d(m["pos"], self._spot(view, "center_bridge")))[:2]
            for h in hills:
                give(take("bow", 1) + take("spear", 1), "hold", self._around(view, h["pos"]))
            give(take("spear", 2) + take("bow", 1) + take("cavalry", 1), "ambush", self._hides(view, "center_bridge", 4))
            say = f"{'と'.join(h['name'] for h in hills)}に陣取り、登ってくる敵を射すくめる"
        elif plan == "wedge":
            give(take("spear", 1) + take("bow", 1), "show", self._hides(view, other, 2))
            give([u["id"] for u in mine if u["id"] not in used], "strike", self._spot(view, lane))
            say = f"{name[other]}に見せ旗を立てて敵を散らし、主力で{name[lane]}を破る"
        else:
            for i, u in enumerate(sorted(mine, key=lambda u: rng.random())):
                jobs[u["id"]] = ["strike", *self._spot(view, lane if i % 3 else other)]
            say = "動ける隊をすべて出し、敵本陣を目指す"
        village = [m["pos"] for m in view["landmarks"] if m["kind"] == "village" and _d(m["pos"], view["my_hq"]) < _d(m["pos"], view["enemy_hq"])]
        for u in mine:  # 残りは村を守る予備
            if u["id"] not in jobs:
                jobs[u["id"]] = ["hold", *min(village, key=lambda p: (_d(p, self._spot(view, lane)), p))]
        return {"day": day, "plan": plan, "say": say, "jobs": jobs, "lane": lane, "resting": [] if plan == "final" else old.get("resting", []),
                "night": rng.random() < 0.6, "back": {}, "tried": {}}

    # ---- 持ち場さがし ----
    @staticmethod
    def _spot(view, mark):
        return list(next(m["pos"] for m in view["landmarks"] if m["id"] == mark))

    @staticmethod
    def _own(view, p):
        return _d(p, view["my_hq"]) < _d(p, view["enemy_hq"])

    def _hides(self, view, mark, n):
        """渡り場に近い自軍側の森。街道に近い順に、間をあけて選ぶ。"""
        c = self._spot(view, mark)
        burnt = {tuple(p) for p in view["burnt"]}
        cells = {k: [] for k in ("forest", "road")}
        for y in range(max(0, c[1] - 9), min(len(view["map"]), c[1] + 10)):
            for x in range(max(0, c[0] - 12), min(len(view["map"][0]), c[0] + 13)):
                kind = view["legend"][view["map"][y][x]]
                if kind in cells and self._own(view, (x, y)) and (x, y) not in burnt:
                    cells[kind].append([x, y])
        roads = cells["road"] or [c]
        order = sorted(cells["forest"], key=lambda p: (min(_d(p, r) for r in roads) * 2 + _d(p, c), _d(p, view["my_hq"]), p))
        out = []
        for p in order:
            if _d(p, c) >= 2 and all(_d(p, q) >= 2 for q in out):
                out.append(p)
            if len(out) == n:
                break
        return out or [min(roads, key=lambda r: (_d(r, c), r))]

    def _around(self, view, p):
        """山頂近くの、険しすぎない高い場所。"""
        spots = [[x, y] for y in range(p[1] - 3, p[1] + 4) for x in range(p[0] - 3, p[0] + 4)
                 if 0 <= y < len(view["map"]) and 0 <= x < len(view["map"][0]) and view["legend"][view["map"][y][x]] not in ("mountain", "river")]
        spots.sort(key=lambda q: (-int(view["height"][q[1]][q[0]]), _d(q, p), _d(q, view["my_hq"]), q))
        return [spots[0], next(q for q in spots if _d(q, spots[0]) >= 2)]

    # ---- 計略 ----
    def _plot(self, view, memo, u, job, foes, mine, rng):
        """火計と挑発の使いどき。"""
        kind = lambda p: view["legend"][view["map"][p[1]][p[0]]]
        burning = {tuple(f["pos"]) for f in view["fires"]} | {tuple(p) for p in view["burnt"]}
        c = view["field"]["plots"]
        reach = c["fire"]["bow_range" if u["arm"] == "bow" else "range"]
        if u["wit"] >= 60 and u["fires_made"] < c["fire"]["limit"]:
            for e in sorted(foes, key=lambda e: -e["troops"]):
                if 1 <= _d(u["pos"], e["pos"]) <= reach and kind(e["pos"]) == "forest" and tuple(e["pos"]) not in burning:
                    if not any(v["id"] != u["id"] and _d(v["pos"], e["pos"]) <= 1 and kind(v["pos"]) == "forest" for v in mine):
                        return {"action": "fire", "target": list(e["pos"]), "aim": f"森ごと{e['name']}隊を焼く"}
        back = memo["back"].get(u["id"], 0)
        prey = [e for e in foes if 2 <= _d(u["pos"], e["pos"]) <= c["provoke"]["range"] and view["turn"] - memo["tried"].get(e["id"], -99) >= 12]
        helpers = sum(v["id"] != u["id"] and _d(v["pos"], u["pos"]) <= 7 for v in mine)
        if prey and helpers >= 2 and back <= view["turn"] and not u["provoke_rest"] and (job == "bait" or u["wit"] >= 74 and job in ("ambush", "show", "hold")):
            e = min(prey, key=lambda e: (_d(u["pos"], e["pos"]), e["id"]))
            memo["tried"][e["id"]] = view["turn"]
            if job == "bait":
                memo["back"][u["id"]] = view["turn"] + 5
            return {"action": "provoke", "target": e["id"], "aim": f"{e['name']}を怒らせ、伏兵の前へ誘い出す"}
        if back > view["turn"] and job == "bait":
            home = self._hides(view, memo["lane"], 1)[0]
            if _d(u["pos"], home) > 1:
                return {"action": "retreat", "target": home, "aim": "逃げると見せて、敵を伏兵の前へ誘う"}
        return None

    # ---- 役目ごとの動き ----
    def _work(self, view, memo, u, job, spot, near):
        goal, there = view["enemy_hq"], u["pos"] == spot
        if job in ("strike", "wing"):
            if _d(u["pos"], spot) <= 1 or _d(u["pos"], goal) < _d(spot, goal):
                return {"action": "move", "target": goal, "aim": "敵の背後から本陣を突く" if job == "wing" else "敵本陣を突く"}
            return {"action": "move", "target": spot, "aim": "遠い渡り場から、敵の背後へ回る" if job == "wing" else "渡り場を越えて攻め込む"}
        if job == "bait":
            if there or memo.get("out"):  # 渡り場に敵がいなければ、向こう岸まで探しに行く
                memo["out"] = 1
                spot = [round(spot[k] + (goal[k] - spot[k]) * 0.35) for k in (0, 1)]
                if _d(u["pos"], spot) <= 1:
                    return {"action": "defend", "aim": "敵の目につく所で待つ"}
                return {"action": "move", "target": spot, "aim": "敵を探し、こちらに気づかせる"}
            return {"action": "move", "target": spot, "aim": "囮となって敵を引き出す"}
        taken = any(v["mine"] and v["id"] != u["id"] and v["pos"] == spot for v in view["units"])
        if not there and not (taken and _d(u["pos"], spot) <= 1):
            aim = {"ambush": "森に伏せて敵を待つ", "show": "見せ旗を立てに向かう", "hold": "持ち場を固める"}[job]
            return {"action": "move", "target": spot, "aim": aim}
        kind = view["legend"][view["map"][u["pos"][1]][u["pos"][0]]]
        if near > 4 and job == "show" and not any(d["by"] == u["id"] for d in view["my_decoys"]) and u["decoys_made"] < view["field"]["plots"]["decoy"]["limit"]:
            return {"action": "decoy", "aim": "見せ旗で大軍を装う"}
        if job == "show":  # 旗のそばにいると見破られるので、離れた森に隠れる
            mark = next((d["pos"] for d in view["my_decoys"] if d["by"] == u["id"]), None)
            if mark and _d(mark, u["pos"]) < 3:
                away = [p for p in self._hides(view, memo["lane"], 5) if _d(p, mark) >= 3]
                if away:
                    memo["jobs"][u["id"]] = ["ambush", *min(away, key=lambda p: (_d(p, u["pos"]), p))]
        if near > 3 and u["arm"] == "spear" and view["traps_made"][u["id"]] < min(view["day"], view["field"]["traps_per_unit"]) and kind not in ("bridge", "ford", "river", "hq"):
            return {"action": "trap", "aim": "持ち場の前に罠を張る"}
        if kind in ("forest", "village", "mountain") and list(u["pos"]) not in [list(p) for p in view["burnt"]]:
            return {"action": "ambush", "aim": "息をひそめて敵を待つ"}
        return {"action": "defend", "aim": "持ち場を固める"}
