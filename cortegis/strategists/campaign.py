"""何日も続く戦のための仮の軍師。

毎朝、兵力差を見てその日の策を選び直し（策の中身は SchemeStrategist と同じ）、日が暮れたら兵を休ませる。
ときどき夜襲をかける。疲れた隊や傷ついた隊は、本陣か村へ下げて立て直す。
"""
import json
import random

from .rule import _d
from .scheme import SCHEMES, SchemeStrategist

COUNCIL = 5  # 軍議を開く時刻
DECISIVE_DAY = 5  # この日からは決戦を挑む


class CampaignStrategist(SchemeStrategist):
    def decide(self, view):
        old = json.loads(view["memo"]) if view["memo"] else {}
        rng = random.Random(f"{view['seed']}:{view['side']}:{view['day']}:campaign")
        fresh = not old or (view["hour"] == COUNCIL and old["day"] != view["day"])
        memo = old
        if fresh:
            memo = {**self._plan(view, rng), "day": view["day"], "resting": old.get("resting", []),
                    "raid_night": rng.random() < 0.6, "last": old.get("scheme")}
            memo["decisive"] = view["day"] >= DECISIVE_DAY or (view["day"] >= 3 and self._ratio(view) >= 1.35)
            if memo["decisive"]:  # 決戦の朝。策を捨て、動ける隊をすべて出す
                memo.update(scheme="press", phase="strike", roles={}, resting=[])
            # 初日は谷の中ほどまで行軍するので長めに待つ。二日目からは昼過ぎに仕掛ける
            memo["until"] = view["turn"] + (13 if view["day"] == 1 else 8)
        self.patience = memo["until"]
        out = super().decide({**view, "memo": json.dumps(memo)})
        memo = json.loads(out["memo"])
        orders = {o["unit"]: o for o in out["orders"]}
        mine = [u for u in view["units"] if u["can_order"]]
        foes = [u for u in view["units"] if not u["mine"] and u["state"] != "routed"]
        night = view["hour"] >= 18 or view["hour"] < COUNCIL
        raiders = self._raiders(memo, mine) if night and memo["raid_night"] else []
        for u in mine:
            near = min((_d(u["pos"], e["pos"]) for e in foes), default=99)
            danger = any(_d(e["pos"], view["my_hq"]) <= 4 for e in foes) and _d(u["pos"], view["my_hq"]) <= 8
            if u["pos"] == view["enemy_hq"]:
                continue
            if u["id"] in raiders:
                o = self._night(view, u, foes)
                if o:
                    orders[u["id"]] = o
                    continue
            if self._must_rest(memo, u, 88 if memo["decisive"] else 70) and not danger:
                orders[u["id"]] = self._rest(view, u, near, "退いて兵を立て直す")
            elif night and not danger and near > 1:
                orders[u["id"]] = self._rest(view, u, near, "夜に備えて兵を休ませる")
        name = f"{SCHEMES[memo['scheme']]}"
        if night:
            plan = "夜襲。闇にまぎれて敵の陣を突く" if raiders and view["hour"] not in (18, 19, 20) else "日が暮れた。兵を休ませ、明日に備える"
        elif len(memo["resting"]) >= max(2, len(mine) - 1):
            plan = "傷ついた隊を下げ、守りを固めて立て直す"
        elif memo["decisive"]:
            plan = "決戦。動ける隊をすべて出し、敵本陣を目指す"
        else:
            plan = out["plan"] if memo["phase"] == "prepare" or memo["scheme"] == "press" else f"{name}から攻めへ。敵を討ち、本陣を目指す"
        return {"plan": plan, "memo": json.dumps(memo, ensure_ascii=False), "orders": list(orders.values())}

    def _choose(self, view, rng):
        """勝っていれば攻めの策、負けていれば守りの策を選びやすくする。敵の兵力は最後に見た数から見積もる。"""
        ratio = self._ratio(view)
        if view["day"] == 1:
            weights = {"lure": 3, "raid": 3, "height": 3, "press": 1}
        elif ratio > 1.15:
            weights = {"press": 5, "raid": 3, "lure": 1, "height": 1}
        elif ratio < 0.87:
            weights = {"lure": 4, "height": 3, "raid": 2, "press": 1}
        else:
            weights = {"lure": 2, "raid": 3, "height": 1, "press": 3}
        last = json.loads(view["memo"]).get("scheme") if view["memo"] else None
        if last:
            weights[last] *= 0.4  # 同じ策を続けにくくする
        keys = sorted(weights)
        return rng.choices(keys, [weights[k] for k in keys])[0]

    @staticmethod
    def _ratio(view):
        known = {u["id"]: u["troops"] for u in view["units"] if not u["mine"]}
        known.update({i: k["troops"] for i, k in view["last_seen"].items()})
        ours = sum(u["troops"] for u in view["units"] if u["mine"])
        unseen = len([1 for u in view["units"] if u["mine"]]) if not known else 0  # まだ誰も見ていなければ互角とみる
        return ours / max(1, sum(known.values()) + unseen * 1000)

    @staticmethod
    def _raiders(memo, mine):
        fit = [u for u in mine if u["fatigue"] <= 45 and u["troops"] >= u["initial"] * 0.4 and u["morale"] >= 45 and u["arm"] != "bow"]
        return [u["id"] for u in sorted(fit, key=lambda u: (u["arm"] != "cavalry", u["fatigue"], u["id"]))[:2]]

    @staticmethod
    def _night(view, u, foes):
        """夜九時までは休み、それから近くの敵の陣へ忍び寄る。"""
        if 18 <= view["hour"] <= 20:
            return None
        if foes:
            e = min(foes, key=lambda e: (_d(u["pos"], e["pos"]), e["troops"]))
            if _d(u["pos"], e["pos"]) <= 5:
                return {"unit": u["id"], "action": "attack", "target": e["id"], "aim": f"{e['name']}隊の寝込みを襲う"}
        spots = [k["pos"] for k in view["last_seen"].values() if _d(k["pos"], u["pos"]) <= 9]
        if spots and view["hour"] != 4:
            return {"unit": u["id"], "action": "move", "target": min(spots, key=lambda p: _d(p, u["pos"])), "aim": "敵の陣へ忍び寄る"}
        return None

    @staticmethod
    def _must_rest(memo, u, limit):
        """休み始めたら、十分に戻るまで出さない。"""
        tired = u["fatigue"] >= limit or u["morale"] <= 35 or (limit < 80 and u["troops"] < u["initial"] * 0.5 and u["scattered"] >= 60)
        if u["id"] in memo["resting"]:
            if u["fatigue"] <= 15 and u["morale"] >= 55 and (u["scattered"] < 40 or limit > 80):
                memo["resting"].remove(u["id"])
        elif tired:
            memo["resting"].append(u["id"])
        return u["id"] in memo["resting"]

    @staticmethod
    def _rest(view, u, near, aim):
        homes = [view["my_hq"]] + [m["pos"] for m in view["landmarks"] if m["kind"] == "village" and view["landmark_owner"].get(m["id"]) == view["side"]]
        home = min(homes, key=lambda p: _d(p, u["pos"]))
        hurt = u["id"] in json.loads(view["memo"] or "{}").get("resting", []) or u["scattered"] >= 60
        if _d(u["pos"], home) > 2 and (near <= 4 or hurt):
            return {"unit": u["id"], "action": "retreat", "target": home, "aim": aim}
        return {"unit": u["id"], "action": "defend", "aim": aim}
