"""設定から、仕様書 docs/rules.md（第1版）、docs/rules_v2.md（第2版）、docs/rules_v3.md（第3版）と作戦の手引き mockups/tactics.html を作る。

  python3 tools/make_spec.py          作り直す
  python3 tools/make_spec.py --check  設定と食い違っていないかだけ調べる
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cortegis.record import load_setting  # noqa: E402
from cortegis.spec import book  # noqa: E402

FIELDS = ("yatsudani_duel", "trial_sewatari", "trial_miyama", "trial_hirono")


def build():
    """{書き出す先: 中身}"""
    cfgs = [load_setting(ROOT / "config/balance.json", ROOT / f"config/scenario_{f}.json") for f in FIELDS]
    cfg = cfgs[0][0]
    out = {ROOT / "docs/rules.md": book(cfg, [(sc, c) for c, sc in cfgs])}
    for n, name in ((2, "free"), (3, "v3")):
        new, sc = load_setting(ROOT / "config/balance.json", ROOT / f"config/scenario_yatsudani_{name}.json")
        out[ROOT / f"docs/rules_v{n}.md"] = book(new, [(sc, new)], " と ".join(f"`config/rules_v{i}.json`" for i in range(1, n + 1)))
    page = ROOT / "mockups/tactics.src.html"
    if page.exists():
        out[ROOT / "mockups/tactics.html"] = fill(page.read_text(encoding="utf-8"), cfg)
    return out


def fill(text, cfg):
    """⟦式⟧ を設定から計算した値に置き換える。c は設定、p は計略、f は広い戦場の決まり、k は昼夜の決まり、m は士気。"""
    f = cfg["field"]
    names = {"c": cfg, "f": f, "p": f["plots"], "k": f["calendar"], "m": cfg["morale"], "b": cfg["combat"], "js": lambda x: json.dumps(x, ensure_ascii=False),
             "pc": lambda x: f"{round(x * 100, 1):g}"}

    def one(hit):
        v = eval(hit.group(1), {"__builtins__": {"round": round, "abs": abs, "min": min}}, names)  # 式はこのリポジトリのひな形にだけ書く
        return f"{v:g}" if isinstance(v, float) else str(v)
    return re.sub("⟦(.+?)⟧", one, text)


if __name__ == "__main__":
    stale = [p for p, t in build().items() if not p.exists() or p.read_text(encoding="utf-8") != t]
    if "--check" in sys.argv:
        print("\n".join(f"古い: {p.relative_to(ROOT)}" for p in stale) or "設定と一致")
        sys.exit(bool(stale))
    for p, t in build().items():
        p.write_text(t, encoding="utf-8")
        print("書いた", p.relative_to(ROOT))
