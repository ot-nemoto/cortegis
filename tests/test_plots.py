"""計略（挑発、見せ旗、火計）と、十隊どうしの広い戦場の検査。"""
import json
import unittest
from pathlib import Path

from cortegis.board import SIDES, Board, merge
from cortegis.engine import new_battle, step
from cortegis.record import load_setting
from cortegis.runner import run_battle
from cortegis.view import build_view

ROOT = Path(__file__).resolve().parent.parent
CFG, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani.json")


class Plots(unittest.TestCase):
    def setUp(self):
        self.cfg = CFG
        self.s = new_battle(SC, CFG, 1)
        for u in self.s["units"].values():
            u["trait"], u["skill"]["chance"] = "calm", 0
        self.u = self.s["units"]
        self.recs = []

    def go(self, *orders, east=()):
        replies = {"west": {"plan": "", "orders": list(orders)}, "east": {"plan": "", "orders": list(east)}}
        self.s, rec = step(self.s, replies, SC, self.cfg)
        self.u = self.s["units"]
        self.recs.append(rec)
        return rec

    def sure(self, **plots):
        self.cfg = merge(CFG, {"field": {"plots": plots}})

    def test_map_and_armies_are_fair(self):
        flip = str.maketrans("WE", "EW")
        self.assertEqual([r[::-1].translate(flip) for r in SC["map"][::-1]], SC["map"])
        self.assertEqual([r[::-1] for r in SC["height"][::-1]], SC["height"])
        b = Board(SC, CFG)
        at = {s: {(u["arm"], *u["pos"]) for u in SC["armies"][s]["units"]} for s in SIDES}
        self.assertEqual({(a, b.w - 1 - x, b.h - 1 - y) for a, x, y in at["west"]}, at["east"])
        self.assertEqual([len(SC["armies"][s]["units"]) for s in SIDES], [10, 10])
        self.assertEqual(len({u["glyph"] for s in SIDES for u in SC["armies"][s]["units"]}), 20)

    def test_provoked_unit_ignores_orders_and_chases(self):
        self.sure(provoke={"base": 2})
        self.u["kirishima"]["pos"], self.u["misaki"]["pos"] = [35, 17], [38, 17]
        rec = self.go({"unit": "kirishima", "action": "provoke", "target": "misaki"}, east=[{"unit": "misaki", "action": "defend"}])
        self.assertIn("provoked", [e["type"] for e in rec["events"]])
        rec = self.go(east=[{"unit": "misaki", "action": "retreat"}])
        self.assertIn("misaki", rec["angry"])
        self.assertLess(self.u["misaki"]["pos"][0], 38)  # 後退の命令に背き、挑発した隊へ向かう
        for _ in range(8):
            rec = self.go()
        self.assertEqual(rec["angry"], [])  # やがて冷める

    def decoy(self):
        self.u["fukami"]["pos"], self.u["nada"]["pos"] = [29, 18], [34, 18]
        for _ in range(2):
            self.go({"unit": "fukami", "action": "decoy"})
        self.u["fukami"]["pos"] = [12, 24]

    def test_decoy_looks_exactly_like_the_unit(self):
        self.decoy()
        seen = {u["id"]: u for u in build_view(self.s, SC, CFG, "east", self.recs)["units"]}
        self.assertEqual(seen["fukami"]["pos"], [29, 18])
        self.assertEqual(set(seen["fukami"]), {"id", "name", "side", "arm", "pos", "troops", "initial", "morale", "state", "mine", "can_order"} | (set(seen["nada"]) & {"provoke_rest"} & set(seen["fukami"])))
        self.assertNotIn("見せ旗", json.dumps(build_view(self.s, SC, CFG, "east", self.recs)["history"], ensure_ascii=False))

    def test_decoy_is_attacked_then_exposed(self):
        self.decoy()
        rec = self.go(east=[{"unit": "nada", "action": "attack", "target": "fukami"}])
        self.assertFalse([e for e in rec["events"] if e["type"] == "invalid_order" and e["unit"] == "nada"])
        self.assertNotIn("見せ旗", json.dumps(build_view(self.s, SC, CFG, "east", self.recs[-1:])["history"], ensure_ascii=False) if "decoy_exposed" not in [e["type"] for e in rec["events"]] else "")  # 命令の結果からも漏らさない
        kinds = [e["type"] for e in rec["events"]]
        while "decoy_exposed" not in kinds and self.s["turn"] < 9:
            kinds = [e["type"] for e in self.go(east=[{"unit": "nada", "action": "attack", "target": "fukami"}])["events"]]
        self.assertIn("decoy_exposed", kinds)
        self.assertNotIn("fukami", [u["id"] for u in build_view(self.s, SC, CFG, "east", self.recs)["units"]])

    def test_fire_burns_those_inside_and_leaves_ash(self):
        self.sure(fire={"base": 2, "spread": 0})
        forest = next([x, y] for y in range(10, 30) for x in range(10, 50) if SC["map"][y][x] == "F" and SC["map"][y][x - 1] == "F")
        self.u["yukishiro"]["pos"], self.u["nada"]["pos"] = [forest[0] - 1, forest[1]], list(forest)
        rec = self.go({"unit": "yukishiro", "action": "fire", "target": forest})
        self.assertLessEqual({"fire"}, {e["type"] for e in rec["events"]})
        for _ in range(3):
            self.go()
        self.assertIn(forest, self.s["burnt"])
        self.assertEqual(Board(SC, CFG).load(self.s).terrain(forest), "burnt")
        self.u["yukishiro"]["pos"] = [forest[0] - 1, forest[1]]
        rec = self.go({"unit": "yukishiro", "action": "fire", "target": forest})
        self.assertIn("燃える森ではない", [e.get("reason") for e in rec["events"]])

    def test_same_seed(self):
        cfg = merge(CFG, {"max_turns": 30})
        a, b = (json.dumps(run_battle(SC, cfg, 5)) for _ in range(2))
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
