"""腕試しの戦場と、ノウハウの隔離の検査。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import duel  # noqa: E402
import trial  # noqa: E402

from cortegis.board import Board  # noqa: E402
from cortegis.record import load_setting  # noqa: E402


class FakeAgent:
    """決まった返事をする軍師。渡された文は log に残る。"""
    leak = ""

    def __init__(self, log, role=""):
        self.log, self.tokens, self.p = log, {}, type("P", (), {"poll": lambda s: 0})()

    def say(self, text):
        self.log.append({"to": text})
        ids = [ln.split()[1] for ln in text.splitlines() if ln.startswith("- ") and "今の命令" not in ln and " | " in ln and "近い味方" not in ln]
        r = '```json\n{"plan": "守る%s", "hours": 8, "orders": [%s]}\n```' % (self.leak, ",".join('{"unit": "%s", "action": "defend"}' % i for i in ids))
        self.log.append({"from": r})
        return r

    def close(self):
        pass


class Trial(unittest.TestCase):
    def test_fields_are_symmetric_and_connected(self):
        for f in trial.FIELDS:
            cfg, sc = load_setting(ROOT / "config/balance.json", ROOT / f"config/scenario_trial_{f}.json")
            board, a = Board(sc, cfg), sc["armies"]
            self.assertEqual([r[::-1].translate(str.maketrans("WE", "EW")) for r in sc["map"][::-1]], sc["map"])
            self.assertEqual([r[::-1] for r in sc["height"][::-1]], sc["height"])
            self.assertEqual(cfg["max_turns"], 36)
            spots = {s: sorted((u["arm"], *u["pos"]) for u in a[s]["units"]) for s in a}
            self.assertEqual(spots["west"], sorted((k, 30 - x, 18 - y) for k, x, y in spots["east"]))
            self.assertEqual(len({p for s in spots.values() for _, *p in ((k, x, y) for k, x, y in s) for p in [tuple(p)]}), 20)
            at = {"turn": 1, "units": [{"id": "x", "arm": "spear", "pos": a["west"]["hq"]}], "foes": [], "burnt": [], "fires": []}
            self.assertIn("時間", duel.route(board, at, "west", "x", tuple(a["east"]["hq"])))

    def play(self, leak=""):
        import tempfile
        old, trial.Agent, FakeAgent.leak = trial.Agent, FakeAgent, leak
        try:
            with tempfile.TemporaryDirectory() as d:
                return trial.play("hirono", 1, {"west": "- 罠は敵が来る前に仕掛け終えておく。ひみつの教え", "east": ""}, d + "/b", until=3)
        finally:
            trial.Agent = old

    def test_only_the_owner_gets_the_notes(self):
        _, logs, _ = self.play()
        self.assertIn("ひみつの教え", logs["west"][0]["to"])
        self.assertNotIn("ひみつの教え", str(logs["east"]))
        self.assertNotIn("ノウハウ", str(logs["east"]))

    def test_a_leak_voids_the_battle(self):
        with self.assertRaisesRegex(RuntimeError, "漏れた"):
            self.play("罠は敵が来る前に仕掛け終えておく。ひみつの教え")


if __name__ == "__main__":
    unittest.main()
