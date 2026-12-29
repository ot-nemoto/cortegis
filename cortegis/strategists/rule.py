"""仮の軍師。近い敵を攻め、本陣が危なければ守り、崩れかけた隊は下げる。

合戦の初めに種から作戦を一つ選ぶだけの素朴なもの。盤面 view だけを見て決め、敵の命令は知らない。
"""
import json
import random


def _d(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


PLANS = {
    "center": ("中央突破", ["center", "center", "center", "north", "south"]),
    "north": ("北回り", ["north", "north", "north", "center", "center"]),
    "south": ("南回り", ["south", "south", "south", "center", "center"]),
    "spread": ("三橋同時攻め", ["center", "north", "south", "center", "north"]),
}


class RuleStrategist:
    scale = 1  # 戦場の広さに合わせて、敵を気にかける距離を伸ばす倍率

    def decide(self, view):
        rng = random.Random(f"{view['seed']}:{view['side']}:{view['turn']}:rule")
        mine = [u for u in view["units"] if u["can_order"]]
        foes = [u for u in view["units"] if not u["mine"]]
        fighting = [u for u in foes if u["state"] != "routed"]
        memo = json.loads(view["memo"]) if view["memo"] else self._opening(view, mine, rng)
        hq, goal = view["my_hq"], view["enemy_hq"]
        orders = {}

        def give(u, action, aim, target=None):
            o = {"unit": u["id"], "action": action, "aim": aim}
            if target is not None:
                o["target"] = target
            orders[u["id"]] = o

        # 1. 本陣に迫る敵へ、近い隊から二つまで当てる
        threat = sorted((e for e in fighting if _d(e["pos"], hq) <= 3 * self.scale), key=lambda e: _d(e["pos"], hq))
        for e in threat[:2]:
            free = sorted((u for u in mine if u["id"] not in orders), key=lambda u: _d(u["pos"], e["pos"]))
            for u in free[:2]:
                if _d(u["pos"], e["pos"]) <= 7 * self.scale:
                    give(u, "attack", f"本陣に迫る{e['name']}隊を討つ", e["id"])
        for u in mine:
            if u["id"] in orders:
                continue
            near = sorted(fighting, key=lambda e: _d(u["pos"], e["pos"]))
            touching = [e for e in near if _d(u["pos"], e["pos"]) <= 1]
            weak = u["morale"] <= 26 or u["troops"] < u["initial"] * 0.3
            # 2. 弱った隊は下げて立て直す
            if weak and near and _d(u["pos"], near[0]["pos"]) <= 3 * self.scale and _d(u["pos"], hq) > 1:
                give(u, "retreat", "いったん下げて立て直す")
                continue
            if weak and len(fighting) > 1:
                give(u, "defend", "傷ついた隊を休ませる")
                continue
            # 敵本陣が手薄なら、目の前の敵より本陣を優先する
            if u["pos"] == goal:
                give(u, "defend", "敵本陣に居座り、制圧する")
                continue
            if not touching and _d(u["pos"], goal) <= 5 * self.scale and all(_d(e["pos"], goal) >= _d(u["pos"], goal) for e in fighting):
                give(u, "move", "手薄な敵本陣を突く", goal)
                continue
            # 3. 崩れそうな味方が近くにいれば助ける
            needy = [v for v in mine if v is not u and v["morale"] <= 30 and _d(u["pos"], v["pos"]) <= 4 * self.scale
                     and any(_d(v["pos"], e["pos"]) <= 1 for e in fighting)]
            if needy and not touching:
                v = min(needy, key=lambda v: v["morale"])
                give(u, "support", f"崩れかけた{v['name']}隊を救う", v["id"])
                continue
            # 4. 手の届く敵を、相性・弱り具合・味方との挟撃を見て選ぶ
            sight = [e for e in foes if _d(u["pos"], e["pos"]) <= 4 * self.scale and (e["state"] != "routed" or _d(u["pos"], e["pos"]) <= 2)]
            if sight:
                e = max(sight, key=lambda e: self._worth(view, u, e, mine, orders) + rng.random() * 0.25)
                give(u, "attack", self._aim(u, e, mine, orders), e["id"])
                continue
            # 5. 敵が見えなければ、割り当てた橋を通って敵本陣へ
            way = memo["way"].get(u["id"])
            if way and u["id"] not in memo["passed"]:
                spot = next(m for m in view["landmarks"] if m["id"] == way + "_bridge")
                if _d(u["pos"], spot["pos"]) <= 1 or self._across(view, u, spot["pos"]):
                    memo["passed"].append(u["id"])
                else:
                    give(u, "move", f"{spot['name']}を押さえる", spot["pos"])
                    continue
            give(u, "move", "敵本陣を突く", goal)
        label = PLANS[memo["plan"]][0]
        plan = f"{label}の構え。" + (f"本陣に迫る{'・'.join(e['name'] for e in threat[:2])}を先に防ぐ" if threat else "橋を越えて敵本陣を目指す")
        return {"plan": plan, "memo": json.dumps(memo, ensure_ascii=False), "orders": list(orders.values())}

    @staticmethod
    def _opening(view, mine, rng):
        plan = rng.choice(sorted(PLANS))
        ways = PLANS[plan][1]
        order = sorted(mine, key=lambda u: rng.random())
        order = sorted(order, key=lambda u: min(_d(u["pos"], m["pos"]) for m in view["landmarks"] if m["id"] == ways[0] + "_bridge"))
        return {"plan": plan, "way": {u["id"]: ways[i % len(ways)] for i, u in enumerate(order)}, "passed": []}

    @staticmethod
    def _across(view, u, spot):
        return (u["pos"][0] - spot[0]) * (view["enemy_hq"][0] - spot[0]) > 0

    @staticmethod
    def _worth(view, u, e, mine, orders):
        s = view["rules"]["matchup"][u["arm"]][e["arm"]] * 2 - view["rules"]["matchup"][e["arm"]][u["arm"]] * 1.5
        s -= _d(u["pos"], e["pos"]) * 0.5
        s += (1 - e["troops"] / e["initial"]) * 1.2 + (0.4 if e["state"] == "wavering" else 0)
        s += 0.6 * sum(1 for o in orders.values() if o.get("target") == e["id"])
        s -= 0.8 if e["state"] == "routed" else 0
        s -= _d(e["pos"], view["my_hq"]) * 0.03
        ter = view["rules"]["terrain"][view["legend"][view["map"][e["pos"][1]][e["pos"][0]]]]
        return s - (ter["defense"] - 1) * 1.5

    @staticmethod
    def _aim(u, e, mine, orders):
        others = [v["name"] for v in mine if orders.get(v["id"], {}).get("target") == e["id"]]
        if e["state"] == "routed":
            return f"逃げる{e['name']}隊に止めを刺す"
        if others:
            return f"{others[0]}隊と力を合わせて{e['name']}隊を破る"
        return f"{e['name']}隊を破る"
