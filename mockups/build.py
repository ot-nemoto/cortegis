"""観戦画面のサンプルを合戦の記録から作る: python3 mockups/build.py battles/seed-58"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cortegis.record import load_battle, turn_name  # noqa: E402
from cortegis.report import read_narration  # noqa: E402

folder = Path(sys.argv[1])
b, (text, titles) = load_battle(folder), read_narration(folder / "narration.md")
sc, cfg, units = b["scenario"], b["config"], b["initial"]["units"]


def snap(src):
    return {i: {"p": a["pos"], "n": a["troops"], "m": round(a["morale"]), "s": a["state"], "w": a["wounded"]} for i, a in src.items()}


turns = [{"name": "開戦前", "title": "両軍、川を挟む", "text": text["序"], "ev": [], "fight": [], "after": snap(units)}]
for r in b["records"]:
    by_id = {e["id"]: e["text"] for e in r["events"]}
    turns.append({"name": turn_name(r["turn"]), "title": titles[r["turn"]], "text": text[r["turn"]], "ev": [by_id[i] for i in r["highlights"]],
                  "fight": [[*c["units"], c["melee"]] for c in r["clashes"]], "after": snap(r["after"])})
data = {"map": sc["map"], "marks": sc["landmarks"], "turns": turns, "review": text["総評"], "units": {i: {
    **{k: u[k] for k in ("name", "kana", "glyph", "side", "arm", "initial", "persona")}, "armname": cfg["arms"][u["arm"]]["name"],
    "trait": cfg["traits"][u["trait"]]["name"], "skill": u["skill"]["name"], "skilltext": u["skill"]["text"]} for i, u in units.items()}}
page = (HERE / "template.html").read_text("utf-8").replace("/*DATA*/", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
(HERE / "viewer.html").write_text(page, "utf-8")
print("作成: mockups/viewer.html")
