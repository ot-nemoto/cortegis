"""仕様だけの対戦の道具。止まっても同じ戦の続きになること、相手の情報が渡らないこと。"""
import json
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from cortegis.board import merge
from cortegis.record import load_battle, load_setting

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import battle  # noqa: E402
import trial  # noqa: E402

CFG, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_yatsudani_duel.json")
CFG = merge(CFG, {"max_turns": 60})


class Fake:
    """いつも同じ所へ攻め寄せる、偽の軍師。"""
    left = 10**9

    def __init__(self, log):
        self.log, self.tokens, self.p = log, Counter(), self

    def poll(self):
        return 0

    def close(self):
        pass

    def say(self, text):
        if Fake.left <= 0:
            raise trial.Limit("上限")
        Fake.left -= 1
        self.log.append({"to": text})
        self.tokens["output_tokens"] += 1
        side = "west" if "白嶺軍の軍師へ" in text else "east" if "朱浜軍の軍師へ" in text else None
        if side:
            units = [u["id"] for u in SC["armies"][side]["units"]]
            return json.dumps({"plan": f"{side}の策", "why": f"{side}の読み", "hours": 2, "orders": [{"unit": i, "action": "move", "target": [30, 18 + n % 3]} for n, i in enumerate(units)]})
        return json.dumps({"why": "続ける", "hours": 2, "orders": []})


class Battle(unittest.TestCase):
    def go(self, folder):
        with redirect_stdout(StringIO()):
            return battle.play(SC, CFG, folder, Fake)

    def test_resumes_the_same_battle(self):
        with tempfile.TemporaryDirectory() as t:
            a = Path(t) / "a"
            Fake.left = 25
            with self.assertRaises(trial.Limit):
                self.go(a)
            held = [(r["turn"], r["after"]) for r in load_battle(a)["records"]]
            n = len(json.loads((a / "councils.json").read_text("utf-8")))
            Fake.left = 10**9
            self.go(a)
            new = load_battle(a)
            self.assertEqual([(r["turn"], r["after"]) for r in new["records"]][:len(held)], held)
            self.assertGreater(len(json.loads((a / "councils.json").read_text("utf-8"))), n)
            self.assertIsNotNone(new["result"])

    def test_memory_has_only_own_side(self):
        seen = []
        real, battle.RENEW = Fake.say, 5
        Fake.say = lambda self, text: (seen.append(text), real(self, text))[1]
        try:
            with tempfile.TemporaryDirectory() as t:
                self.go(Path(t) / "b")
        finally:
            Fake.say, battle.RENEW = real, 20
        again = [x for x in seen if "これまでの自軍の記録" in x]
        self.assertGreaterEqual(len(again), 2)
        self.assertTrue(any("隊を見つけた" in x.split("これまでの自軍の記録")[1].split("\n---\n")[0] for x in again))
        for x in again:
            own, other = ("west", "east") if "白嶺軍の軍師へ" in x else ("east", "west")
            self.assertIn(f"{own}の策", x)
            self.assertNotIn(f"{other}の策", x)


if __name__ == "__main__":
    unittest.main()
