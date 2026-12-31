"""二人のエージェントの戦場で足した決まり（通り抜け、敵を避ける道、潜伏、射撃）の検査。"""
import sys
import unittest
from pathlib import Path

from cortegis.board import Board, dist
from cortegis.engine import new_battle, step
from cortegis.record import load_setting

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import duel  # noqa: E402

OLD, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani.json")
CFG, DUEL = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_duel.json")


class Drill(unittest.TestCase):
    def setUp(self):
        self.cfg = CFG
        self.s = new_battle(DUEL, CFG, 1)
        self.u = self.s["units"]
        for i, u in enumerate(self.u.values()):  # 使わない隊は、互いに見えない隅へ
            u["trait"], u["skill"]["chance"] = "calm", 0
            u["pos"] = [i, 0] if u["side"] == "west" else [60 - i % 10, 36]

    def go(self, *orders, east=()):
        self.s, rec = step(self.s, {"west": {"plan": "", "orders": list(orders)}, "east": {"plan": "", "orders": list(east)}}, DUEL, self.cfg)
        self.u = self.s["units"]
        return rec

    def test_same_field_as_before(self):
        self.assertEqual((DUEL["map"], DUEL["height"], DUEL["armies"]), (SC["map"], SC["height"], SC["armies"]))

    def test_passes_through_a_friend_on_the_bridge(self):
        for cfg, crossed in ((OLD, False), (CFG, True)):
            self.setUp()
            self.cfg = cfg
            self.u["sawatari"]["pos"], self.u["fukami"]["pos"] = [30, 18], [29, 18]
            self.go({"unit": "sawatari", "action": "defend"}, {"unit": "fukami", "action": "move", "target": [33, 18]})
            self.assertEqual(self.u["sawatari"]["pos"], [30, 18])
            self.assertEqual(self.u["fukami"]["pos"][0] > 30, crossed)

    def test_never_two_units_on_one_square_and_not_through_foes(self):
        self.u["sawatari"]["pos"], self.u["fukami"]["pos"], self.u["samejima"]["pos"] = [30, 18], [29, 18], [31, 18]
        self.go({"unit": "sawatari", "action": "defend"}, {"unit": "fukami", "action": "move", "target": [33, 18]}, east=[{"unit": "samejima", "action": "defend"}])
        self.assertEqual(self.u["fukami"]["pos"], [29, 18])

    def test_angry_unit_is_held_back_by_a_friend(self):
        self.u["nagisa"]["pos"], self.u["sakomizu"]["pos"], self.u["kirishima"]["pos"] = [31, 18], [32, 18], [28, 18]
        self.u["sakomizu"]["angry"] = {"by": "kirishima", "left": 3}
        self.go({"unit": "kirishima", "action": "defend"}, east=[{"unit": "nagisa", "action": "defend"}, {"unit": "sakomizu", "action": "defend"}])
        self.assertGreaterEqual(self.u["sakomizu"]["pos"][0], 31)

    def test_routed_unit_escapes_through_the_line(self):
        self.u["nagisa"].update(pos=[31, 18], state="routed", morale=0, troops=300)
        self.u["hosaka"]["pos"], self.u["shiomi"]["pos"] = [32, 18], [33, 18]
        self.go(east=[{"unit": i, "action": "defend"} for i in ("hosaka", "shiomi")])
        self.assertGreater(dist(self.u["nagisa"]["pos"], [31, 18]), 1)

    def test_move_keeps_away_from_a_seen_foe(self):
        b = Board(DUEL, CFG)
        path = lambda wary: (lambda at, out: [out.append(at := b.next_step(at, (53, 14), {(55, 12)}, set(), False, "cavalry", wary)) or at for _ in range(30) if at != (53, 14)])((55, 9), [])
        near = lambda p: sum(dist(q, (55, 12)) <= 1 for q in p)
        self.assertEqual(near(path(b.beside([(55, 12)]))), 0)

    def test_hidden_unit_lets_the_enemy_go_by(self):
        spot = next([x, y] for y in range(3, 34) for x in range(12, 26) if all(SC["map"][y][x + d] == "F" for d in (0, 1, 2)))
        for act, shots in (("hide", 0), ("ambush", 1)):
            self.setUp()
            self.u["kirishima"]["pos"], self.u["shiomi"]["pos"] = list(spot), [spot[0] + 2, spot[1]]
            rec = self.go({"unit": "kirishima", "action": act}, east=[{"unit": "shiomi", "action": "defend"}])
            self.assertEqual(sum(c["damage_by"]["kirishima"] > 0 for c in rec["clashes"]), shots)
            if act == "hide":
                self.assertEqual(rec["clashes"], [])
                self.assertNotIn("kirishima", rec["seen"]["east"])

    def test_shoot_does_not_move(self):
        self.u["hayase"]["pos"], self.u["nagisa"]["pos"] = [29, 18], [31, 18]
        rec = self.go({"unit": "hayase", "action": "shoot", "target": "nagisa"}, east=[{"unit": "nagisa", "action": "defend"}])
        self.assertGreater(rec["clashes"][0]["damage_by"]["hayase"], 0)
        self.go({"unit": "hayase", "action": "shoot", "target": "nagisa"}, east=[{"unit": "nagisa", "action": "retreat"}])
        self.assertEqual(self.u["hayase"]["pos"], [29, 18])
        rec = self.go({"unit": "fukami", "action": "shoot", "target": "nagisa"})
        self.assertIn("弓隊ではない", [e.get("reason") for e in rec["events"]])

    def test_new_orders_are_refused_on_the_old_field(self):
        self.cfg = OLD
        rec = self.go({"unit": "hayase", "action": "hide"})
        self.assertIn("知らない命令", [e.get("reason") for e in rec["events"]])

    def test_brief_names_every_order_and_limit(self):
        for side in ("west", "east"):
            text = duel.brief(DUEL, CFG, side)
            for word in ("| hide |", "| shoot |", "戻せる兵", "40%まで", "接近度", "3隊まで"):
                self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
