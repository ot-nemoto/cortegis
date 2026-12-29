"""広い戦場（標高、視界、伏兵、罠）の検査。"""
import json
import tempfile
import unittest
from pathlib import Path

from cortegis.board import SIDES, Board, merge, pos
from cortegis.engine import new_battle, step
from cortegis.record import clock_name, load, load_battle, load_setting, save_battle, turn_name
from cortegis.runner import run_battle
from cortegis.view import build_view

ROOT = Path(__file__).resolve().parent.parent
SC = load(ROOT / "config/scenario_oborodani.json")
CFG = merge(load(ROOT / "config/balance.json"), load(ROOT / "config" / SC["balance"]))
WAIT = {"plan": "", "orders": []}


def one(unit, action, target=None):
    return {"plan": "", "orders": [{"unit": unit, "action": action, "aim": "", **({"target": target} if target else {})}]}


class Field(unittest.TestCase):
    def setUp(self):
        self.s = new_battle(SC, CFG, 1)
        for u in self.s["units"].values():
            u["trait"], u["skill"]["chance"] = "calm", 0
        self.b = Board(SC, CFG)

    def test_symmetric(self):
        flip = str.maketrans("WE", "EW")
        self.assertEqual([r[::-1].translate(flip) for r in SC["map"][::-1]], SC["map"])
        self.assertEqual([r[::-1] for r in SC["height"][::-1]], SC["height"])
        at = {s: {(u["arm"], *u["pos"]) for u in SC["armies"][s]["units"]} for s in SIDES}
        self.assertEqual({(a, self.b.w - 1 - x, self.b.h - 1 - y) for a, x, y in at["west"]}, at["east"])

    def test_same_seed(self):
        a, b = (json.dumps(run_battle(SC, CFG, 5)) for _ in range(2))
        self.assertEqual(a, b)

    def test_unseen_enemy_is_hidden_and_cannot_be_attacked(self):
        v = build_view(self.s, SC, CFG, "west", [])
        self.assertTrue(all(u["mine"] for u in v["units"]))
        self.assertNotIn("isogai", json.dumps(v))
        _, rec = step(self.s, {"west": one("fukami", "attack", "isogai"), "east": WAIT}, SC, CFG)
        self.assertIn("見えていない敵への攻撃", [e.get("reason") for e in rec["events"]])

    def test_history_does_not_leak_unseen_positions(self):
        s, r = step(self.s, {"west": WAIT, "east": WAIT}, SC, CFG)
        self.assertNotIn("isogai", json.dumps(build_view(s, SC, CFG, "west", [r])))

    def test_ambush(self):
        self.s["units"]["fukami"]["pos"], self.s["units"]["nada"]["pos"] = [12, 12], [15, 12]
        self.s["units"]["fukami"]["lurking"] = True
        self.assertNotIn("fukami", self.b.visible(self.s["units"], "east"))
        _, rec = step(self.s, {"west": one("fukami", "ambush"), "east": one("nada", "move", [13, 12])}, SC, CFG)
        self.assertTrue([e for e in rec["events"] if e["type"] == "ambush" and e["target"] == "nada"])

    def test_trap(self):
        self.s["units"]["fukami"]["pos"] = [12, 10]
        s = self.s
        for _ in range(CFG["field"]["trap_turns"]):
            s, rec = step(s, {"west": one("fukami", "trap"), "east": WAIT}, SC, CFG)
        self.assertEqual(len(s["traps"]), 1)
        self.assertEqual(build_view(s, SC, CFG, "east", [rec])["my_traps"], [])
        self.assertNotIn("罠を仕掛け終えた", json.dumps(build_view(s, SC, CFG, "east", [rec])["history"], ensure_ascii=False))
        s["units"]["fukami"]["pos"], s["units"]["nada"]["pos"], s["units"]["nada"]["wit"] = [3, 12], [15, 10], 0
        s, rec = step(s, {"west": WAIT, "east": one("nada", "move", [9, 10])}, SC, CFG)
        e = next(e for e in rec["events"] if e["type"] == "trap_sprung")
        self.assertEqual(s["units"]["nada"]["troops"], 1000 - e["loss"])
        self.assertLessEqual(self.b.w, 31)
        self.assertGreater(pos(s["units"]["nada"])[0], 11)

    def test_ridge_blocks_sight(self):
        u = {"pos": [11, 5]}
        self.assertFalse(self.b.can_see((5, 5), u, 20))


class Week(unittest.TestCase):
    """何日も続く戦（昼夜、疲れ、回復）の検査。"""

    def setUp(self):
        self.cfg, self.sc = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_oborodani_week.json")
        self.s = new_battle(self.sc, self.cfg, 1)
        for u in self.s["units"].values():
            u["trait"], u["skill"]["chance"] = "calm", 0

    def go(self, west=WAIT, east=WAIT):
        self.s, rec = step(self.s, {"west": west, "east": east}, self.sc, self.cfg)
        return rec

    def test_clock(self):
        self.assertEqual(clock_name({"day": 2, "hour": 0}), "二日目 未明12時")
        self.assertEqual([turn_name(n) for n in (99, 100, 101, 120, 150)], ["第九十九刻", "第百刻", "第百一刻", "第百二十刻", "第百五十刻"])
        self.s["turn"] = 12
        self.assertFalse(self.go()["night"])  # 初日の18時
        self.assertTrue(self.go()["night"])  # 初日の19時

    def test_rest_returns_the_scattered(self):
        u = self.s["units"]["takatori"]
        u.update(troops=500, fatigue=50, scattered=100, pos=list(Board(self.sc, self.cfg).hq["west"]))
        self.go()
        u = self.s["units"]["takatori"]
        c = self.cfg["field"]["calendar"]
        self.assertEqual((u["troops"], u["fatigue"], u["scattered"]), (500 + c["return_per_turn"], 50 - c["rest_shelter"], 100 - c["return_per_turn"]))

    def test_slow_ground_takes_hours(self):
        """1時間で越えられない森へも、歩き続ければ入れる。1ターンに動けるのは街道で2マスまで。"""
        rec = [self.go({"plan": "", "orders": [{"unit": "takatori", "action": "move", "target": list(Board(self.sc, self.cfg).hq["east"]), "aim": ""}]}) for _ in range(12)]
        steps = [abs(r["after"]["takatori"]["pos"][0] - r["before"]["takatori"]["pos"][0]) + abs(r["after"]["takatori"]["pos"][1] - r["before"]["takatori"]["pos"][1]) for r in rec]
        self.assertLessEqual(max(steps), 3)
        self.assertGreater(sum(steps), 6)

    def test_hundredth_turn_loads_in_order(self):
        b = run_battle(self.sc, merge(self.cfg, {"max_turns": 101}), 57)
        with tempfile.TemporaryDirectory() as d:
            save_battle(Path(d), b, self.sc, self.cfg)
            self.assertEqual([r["turn"] for r in load_battle(Path(d))["records"]], list(range(1, 102)))

    def test_night_raid(self):
        self.s["turn"] = 16
        for u in self.s["units"].values():
            u["pos"] = list(Board(self.sc, self.cfg).hq[u["side"]])
        self.s["units"]["takatori"]["pos"], self.s["units"]["nada"]["pos"] = [14, 9], [16, 9]
        order = {"plan": "", "orders": [{"unit": "takatori", "action": "attack", "target": "nada", "aim": ""}]}
        ev = [e["type"] for _ in range(3) for e in self.go(order)["events"]]
        self.assertEqual(ev.count("night_raid"), 1)  # 戦いが始まったあとは夜襲にならない

    def test_same_seed(self):
        cfg = merge(self.cfg, {"max_turns": 40})
        a, b = (json.dumps(run_battle(self.sc, cfg, 5)) for _ in range(2))
        self.assertEqual(a, b)

if __name__ == "__main__":
    unittest.main()
