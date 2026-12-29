"""毎時進む合戦の検査。"""
import json
import tempfile
import unittest
from pathlib import Path

from cortegis import live
from cortegis.record import load_battle, load_setting
from cortegis.runner import run_battle

ROOT = Path(__file__).resolve().parent.parent
CFG, SC = load_setting(ROOT / "config/balance.json", ROOT / "config/scenario_oborodani_week.json")
AT = "2027-01-01T06:00+09:00"


class Live(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "live"
        live.start(self.dir, SC, CFG, AT, 57)

    def tick(self, now):
        return live.tick(self.dir, now)[0]

    def test_follows_the_clock_and_catches_up(self):
        self.assertEqual(self.tick("2027-01-01T05:59+09:00"), 0)
        self.assertEqual(self.tick("2027-01-01T06:00+09:00"), 1)
        self.assertEqual(self.tick("2027-01-01T06:40+09:00"), 0)  # 同じ時間に二度動かしても進まない
        self.assertEqual(self.tick("2027-01-01T10:15+09:00"), 4)  # 3回抜けても追いつく
        b = load_battle(self.dir)
        self.assertEqual((b["turns"], b["records"][-1]["hour"]), (5, 10))  # 合戦の中の時刻と実際の時刻がそろう

    def test_same_as_playing_at_once(self):
        for h in range(6, 24):
            self.tick(f"2027-01-01T{h:02d}:20+09:00")
        for d in range(2, 9):
            self.tick(f"2027-01-{d:02d}T06:00+09:00")
        whole, b = json.loads(json.dumps(run_battle(SC, CFG, 57))), load_battle(self.dir)
        self.assertEqual(b["records"], whole["records"])
        self.assertEqual(b["final"], whole["final"])
        self.assertEqual(self.tick("2027-02-01T06:00+09:00"), 0)  # 決着のあとは進まない

    def test_does_not_overwrite(self):
        with self.assertRaises(SystemExit):
            live.start(self.dir, SC, CFG, AT, 1)


if __name__ == "__main__":
    unittest.main()
