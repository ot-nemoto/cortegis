"""ルール第1版の決まり（総崩れの猶予、接近度、見せ旗、火計、軍議）と、仕様書が設定とずれていないことの検査。"""
import copy
import json
import sys
import unittest
from pathlib import Path

from cortegis.board import dist, merge
from cortegis.engine import new_battle, step
from cortegis.record import load, load_battle, load_setting
from cortegis.runner import replay
from cortegis.spec import book
from cortegis.view import build_view

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import duel  # noqa: E402
import make_spec  # noqa: E402

CFG, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_duel.json")
SILENT = {  # 文に出さなくてよい値。倍率が1のもの、隣と書いた1マス、道選びと記録のための内部の値
    ("arms", "spear", "range"), ("arms", "cavalry", "range"), ("combat", "stance_attack", "attack"), ("combat", "stance_attack", "support"),
    ("combat", "stance_defense", "attack"), ("combat", "stance_defense", "support"), ("traits", "calm", "chance"), ("field", "slow_cost"),
    ("field", "near_place"), ("field", "calendar", "history_turns"), ("field", "plots", "fire", "range"), ("field", "drill", "avoid")}


def leaves(d, path=()):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from leaves(v, path + (k,))
        elif isinstance(v, (int, float)):
            yield path + (k,), v


class Rules(unittest.TestCase):
    def setUp(self):
        self.cfg, self.s = CFG, new_battle(SC, CFG, 1)
        self.u = self.s["units"]
        for i, u in enumerate(self.u.values()):  # 互いに見えない隅へ
            u["trait"], u["skill"]["chance"] = "calm", 0
            u["pos"] = [i, 0] if u["side"] == "west" else [60 - i % 10, 36]

    def go(self, *orders):
        self.s, rec = step(self.s, {"west": {"plan": "", "orders": list(orders)}, "east": {"plan": "", "orders": []}}, SC, self.cfg)
        self.u = self.s["units"]
        return [e["type"] for e in rec["events"]]

    def lose(self, left):
        for u in [u for u in self.u.values() if u["side"] == "east"][left:]:
            u.update(state="destroyed", troops=0)

    def test_collapse_needs_three_hours(self):
        self.lose(4)
        self.assertIn("crumbling", self.go())
        self.go()
        self.assertIsNone(self.s["result"])
        self.go()
        self.assertEqual((self.s["result"]["how"], self.s["result"]["winner"]), ("army_broken", "west"))

    def test_collapse_is_escaped_by_recovering(self):
        self.lose(4)
        self.go()
        back = [u for u in self.u.values() if u["side"] == "east"][4]
        back.update(state="normal", troops=500, morale=60)
        self.assertIn("recovered", self.go())
        self.assertEqual(self.s["thin"]["east"], 0)
        self.assertIsNone(self.s["result"])

    def test_no_one_left_ends_at_once(self):
        self.lose(0)
        self.go()
        self.assertEqual(self.s["result"]["how"], "army_broken")

    def test_only_own_army_is_told_of_its_brink(self):
        self.lose(4)
        self.s, rec = step(self.s, {s: {"plan": "", "orders": []} for s in ("west", "east")}, SC, CFG)
        west, east = (build_view(self.s, SC, CFG, s, [rec]) for s in ("west", "east"))
        self.assertEqual((west["thin"], east["thin"]), (0, 1))
        self.assertNotIn("瀬戸際", str(west["history"]))

    def test_approach_is_the_mean_of_three(self):
        hq = {s: SC["armies"][s]["hq"] for s in ("west", "east")}
        full = dist(hq["west"], hq["east"])
        self.go()
        near = sorted(dist(u["pos"], hq["east"]) for u in self.u.values() if u["side"] == "west")[:3]
        self.assertAlmostEqual(self.s["score"]["west"]["approach"], sum(max(0, 1 - d / full) for d in near) / 3, places=3)

    def test_flag_morale_moves(self):
        self.u["fukami"].update(pos=[20, 18], morale=60)
        for _ in range(2):
            self.go({"unit": "fukami", "action": "decoy"})
        self.u["fukami"]["pos"] = [0, 1]
        self.u["hosaka"]["pos"] = [25, 18]
        seen = []
        for _ in range(3):
            seen.append(next(u["morale"] for u in build_view(self.s, SC, CFG, "east", [])["units"] if u["id"] == "fukami"))
            self.go()
        self.assertEqual(len(set(seen)), 3)
        self.assertNotIn(72, seen)

    def test_fire_catches_the_unit_inside(self):
        self.cfg = merge(CFG, {"field": {"plots": {"fire": {"base": 2, "spread": 0}}}})
        wood = next([x, y] for y in range(3, 34) for x in range(3, 57) if SC["map"][y][x] == "F" and SC["map"][y][x - 1] == ".")
        self.u["yukishiro"]["pos"], self.u["nagisa"]["pos"] = [wood[0] - 1, wood[1]], wood
        kinds = self.go({"unit": "yukishiro", "action": "fire", "target": wood})
        self.assertEqual(kinds.count("burned"), 1)

    def test_council_waits_unless_urgent(self):
        self.assertFalse(duel.pause(CFG, 1, {"sighted", "rout"}))
        self.assertTrue(duel.pause(CFG, 2, {"sighted"}))
        self.assertTrue(duel.pause(CFG, 1, {"hq_breach"}))
        self.assertFalse(duel.pause(CFG, 5, {"clash"}))
        self.assertTrue(duel.pause({}, 1, {"sighted"}))  # 決まりのない昔の設定では、すぐに止まる

    def test_orders_are_at_least_two_hours_apart(self):
        """軍師が毎回1時間を選んでも、急ぎの知らせがなければ2時間ずつ進む。"""
        cfg = merge(CFG, {"max_turns": 6})
        at = []

        def ask(k, texts, flaws, views):
            at.append(views["west"]["turn"])
            return {s: {"plan": "", "hours": 1, "orders": []} for s in ("west", "east")}
        duel.fight(SC, cfg, 1, 6, ask, lambda *_: None)
        self.assertEqual(len(at), 3)


class Spec(unittest.TestCase):
    def test_documents_match_the_setting(self):
        for path, text in make_spec.build().items():
            self.assertTrue(path.read_text(encoding="utf-8") == text, f"{path.name} が古い。python3 tools/make_spec.py で作り直す")

    def test_every_number_is_written(self):
        """設定のどの数を変えても、仕様書の文が変わる。変わらなければ書きもらしている。"""
        before = book(CFG, [(SC, CFG)])
        silent = set()
        for path, v in leaves(CFG):
            if path[0] == "drama":
                continue
            c = copy.deepcopy(CFG)
            d = c
            for k in path[:-1]:
                d = d[k]
            d[path[-1]] = not v if isinstance(v, bool) else v + 1
            if book(c, [(SC, c)]) == before:
                silent.add(path)
        self.assertEqual(silent, SILENT)


class Frozen(unittest.TestCase):
    """ルール第1版は凍結した。落ちたら第1版を直さず、rules_v2.json を作って版を上げる。"""
    def test_numbers_and_engine_have_not_moved(self):
        for field in ("sewatari", "miyama"):
            folder = ROOT / f"trials/rules-v1-check/{field}-60h"
            old = load_battle(folder)
            cfg, sc = load_setting(ROOT / "config/balance.json", ROOT / f"config/scenario_trial_{field}.json")
            self.assertEqual(old["config"], json.loads(json.dumps(cfg)))
            self.assertEqual({k: old["scenario"][k] for k in ("map", "height", "armies")}, {k: sc[k] for k in ("map", "height", "armies")})
            new = json.loads(json.dumps(replay(old["scenario"], old["config"], old["seed"], load(folder / "replies.json"))))
            self.assertTrue(new["records"] == old["records"] and new["final"] == old["final"], f"{field} の戦を再現できない")


if __name__ == "__main__":
    unittest.main()
