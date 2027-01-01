"""ルール第3版。敵と組み合う味方の後ろで詰まらず、空いた脇へ回ること。第2版までの動きは変わらないこと。"""
import copy
import json
import unittest
from pathlib import Path

from cortegis.board import Board
from cortegis.engine import step
from cortegis.record import load, load_battle, load_setting
from cortegis.engine import new_battle

ROOT = Path(__file__).resolve().parent.parent
V2, _ = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_free.json")
V3, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_v3.json")
DUEL = ROOT / "battles/yatsudani-duel-5"


class Detour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """五戦目の73ターン目まで。深見は本陣の斜め隣、敵の岬が本陣、雪代と檜山がその隣。"""
        b, cls.replies = load_battle(DUEL), load(DUEL / "replies.json")
        cls.sc, cls.state = b["scenario"], new_battle(b["scenario"], V2, b["seed"])
        for r in cls.replies[:73]:
            cls.state, _ = step(cls.state, r, cls.sc, V2)

    def go(self, cfg, **change):
        s = copy.deepcopy(self.state)
        s["units"]["fukami"].update(change)
        return step(s, self.replies[73], self.sc, cfg)

    def test_goes_round_to_the_free_cell(self):
        self.assertEqual(self.go(V2)[0]["units"]["fukami"]["pos"], [6, 23])
        s, rec = self.go(V3)
        self.assertEqual(s["units"]["fukami"]["pos"], [6, 24])
        self.assertTrue(any(set(c["units"]) == {"fukami", "misaki"} for c in rec["clashes"]))

    def test_path_rule(self):
        b = Board(SC, V3)
        go = lambda here, goal, allies, held: b.next_step(here, goal, {goal}, allies, False, "spear", (), held, 6)
        self.assertEqual(go((6, 23), (5, 24), {(5, 23)}, {(5, 23)}), (6, 24))
        every = {(5, 23), (4, 24), (6, 24), (5, 25)}
        self.assertIn(go((6, 23), (5, 24), every, every), every)  # 囲みが埋まっていれば、後ろで待つ

    def test_only_this_has_changed(self):
        a, b = json.loads(json.dumps(V2)), json.loads(json.dumps(V3))
        self.assertEqual(b["field"]["drill"].pop("detour"), 6)
        self.assertEqual({**a, "rules": ""}, {**b, "rules": ""})


if __name__ == "__main__":
    unittest.main()
