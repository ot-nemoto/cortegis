"""開戦前の布陣。範囲が両軍で対等なこと、地形で変わること、不備の扱い、相手に漏れないこと。"""
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from cortegis.board import SIDES, Board, dist, merge
from cortegis.deploy import area, place, zone
from cortegis.record import load_battle, load_setting

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import battle  # noqa: E402
import test_battle  # noqa: E402

CFG, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_free.json")
V1, _ = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_duel.json")
WEST = [u["id"] for u in SC["armies"]["west"]["units"]]


class Zone(unittest.TestCase):
    def test_same_for_both_sides(self):
        b = Board(SC, CFG)
        for arm in CFG["arms"]:
            west, east = (zone(SC, CFG, s, arm) for s in SIDES)
            self.assertEqual({(b.w - 1 - x, b.h - 1 - y): h for (x, y), h in west.items()}, east)
            self.assertGreater(len(west), 50)

    def test_terrain_limits_reach(self):
        b, hq, spear = Board(SC, CFG), (5, 24), zone(SC, CFG, "west", "spear")
        for p, h in spear.items():
            self.assertTrue(dist(p, hq) <= 8 and h <= 5 and b.terrain(p) not in CFG["deploy"]["forbidden"])
        self.assertIn((5, 29), spear)  # 街道の先
        self.assertIn((6, 31), zone(SC, CFG, "west", "cavalry"))
        self.assertNotIn((11, 24), spear)  # 同じくらいの近さでも、森の奥
        self.assertEqual({k: v for k, v in CFG.items() if k not in ("rules", "deploy")}, {k: v for k, v in V1.items() if k != "rules"})

    def test_default_camp_fits(self):
        for s in SIDES:
            want = {u["id"]: u["pos"] for u in SC["armies"][s]["units"]}
            new, bad = place(SC, CFG, s, want)
            self.assertEqual((bad, {u["id"]: u["pos"] for u in new["armies"][s]["units"]}), ([], want))


class Place(unittest.TestCase):
    def test_faults_are_told_and_every_unit_gets_a_cell(self):
        ids = WEST
        for chosen in (None, [], {ids[0]: [5, 24], ids[1]: [5, 24], ids[2]: [30, 18], ids[3]: "x", ids[4]: [True, 3], "nada": [5, 23]}):
            new, bad = place(SC, CFG, "west", chosen)
            at = [tuple(u["pos"]) for u in new["armies"]["west"]["units"]]
            self.assertEqual(len(set(at)), 10)
            self.assertTrue(all(tuple(u["pos"]) in zone(SC, CFG, "west", u["arm"]) for u in new["armies"]["west"]["units"]))
            self.assertGreaterEqual(len(bad), 9)
            self.assertEqual(new["armies"]["east"], SC["armies"]["east"])

    def test_map_shows_only_allowed_cells(self):
        text = area(SC, CFG, "west").split("標高")[0].split("```")[1]
        n = sum(1 for row in text.strip().splitlines()[1:] for c in row.split()[1:] if c != "×")
        self.assertEqual(n, len(set(zone(SC, CFG, "west", "spear")) | set(zone(SC, CFG, "west", "cavalry"))))


class Battle(unittest.TestCase):
    def test_camp_then_fight_then_resume(self):
        """布陣が合戦に使われ、途中で止めても同じ布陣で続き、相手の布陣は渡らない。"""
        seen, spots = [], {"west": [[5, 24 + n % 5] if n < 5 else [6, 22 + n % 5] for n in range(10)]}
        spots["east"] = [[60 - x, 36 - y] for x, y in spots["west"]]
        real = test_battle.Fake.say

        def say(self, text):
            out = real(self, text)
            seen.append(text)
            if "置き場所を決める" in text:
                side = "west" if "白嶺軍の軍師へ" in text else "east"
                return json.dumps({"plan": f"{side}の布陣", "why": f"{side}の考え", "place": dict(zip([u["id"] for u in SC["armies"][side]["units"]], spots[side]))})
            return out
        test_battle.Fake.say = say
        try:
            with tempfile.TemporaryDirectory() as t, redirect_stdout(StringIO()):
                f, cfg = Path(t) / "a", merge(CFG, {"max_turns": 12})
                test_battle.Fake.left = 5
                with self.assertRaises(battle.trial.Limit):
                    battle.play(SC, cfg, f, test_battle.Fake, {"west": "堅守", "east": "奇策"})
                test_battle.Fake.left = 10**9
                battle.play(SC, cfg, f, test_battle.Fake)
                b = load_battle(f)
        finally:
            test_battle.Fake.say, test_battle.Fake.left = real, 10**9
        for s in SIDES:
            self.assertEqual([u["pos"] for u in b["initial"]["units"].values() if u["side"] == s], spots[s])
        self.assertEqual(sum("置き場所を決める" in x for x in seen), 2)
        again = [x for x in seen if "これまでの自軍の記録" in x]
        self.assertTrue(again)
        for x in (y for y in seen if "の軍師へ" in y):  # 続きから始めた時も、自分の流儀だけが渡る
            own, other = ("堅守", "奇策") if "白嶺軍の軍師へ" in x else ("奇策", "堅守")
            self.assertTrue(f"あなたの流儀: {own}" in x and other not in x)
        for x in again:
            own, other = ("west", "east") if "白嶺軍の軍師へ" in x else ("east", "west")
            self.assertTrue(f"{own}の布陣" in x and f"{other}の布陣" not in x)


if __name__ == "__main__":
    unittest.main()
