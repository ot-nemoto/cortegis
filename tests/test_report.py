import shutil
import tempfile
import unittest
from pathlib import Path

from cortegis import report

SAMPLE = Path(__file__).resolve().parent.parent / "battles/seed-58"


class TestReport(unittest.TestCase):
    def test_sample_has_no_mismatch_and_is_up_to_date(self):
        self.assertEqual(report.check(SAMPLE), [])
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d) / "b"
            shutil.copytree(SAMPLE, copy)
            report.build(copy)
            self.assertEqual((copy / "report.md").read_text("utf-8"), (SAMPLE / "report.md").read_text("utf-8"))

    def test_check_finds_errors(self):
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d) / "b"
            shutil.copytree(SAMPLE, copy)
            p = copy / "narration.md"
            p.write_text(p.read_text("utf-8").replace("## 2 三つの橋\n", "## 2 三つの橋\n\n迫水の「火の穂先」が発動し、9999を討って潰滅させた。\n"), "utf-8")
            text = "\n".join(report.check(copy))
            for word in ("発動していないスキル", "数字9999", "「潰滅」"):
                self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
