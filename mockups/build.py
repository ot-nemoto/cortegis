"""観戦画面のサンプルを合戦の記録から作る: python3 mockups/build.py battles/seed-58 [出力名] [最初に開くターン]"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cortegis.record import clock_name, load_battle, turn_name  # noqa: E402
from cortegis.report import read_narration  # noqa: E402

from cortegis.board import SIDES, Board  # noqa: E402
from cortegis.view import _told  # noqa: E402

folder, out = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "viewer.html"
start = int(sys.argv[3]) if len(sys.argv) > 3 else 12
b = load_battle(folder)
sc, cfg, units = b["scenario"], b["config"], b["initial"]["units"]
board = Board(sc, cfg)
told = (folder / "narration.md").exists()
text, titles = read_narration(folder / "narration.md") if told else ({"序": sc["description"], "総評": ""}, {})
HEAD = {"hq_captured": "本陣、落ちる", "army_broken": "決着", "timeup": "時間切れ", "hq_breach": "本陣に踏み込む", "destroyed": "一隊、潰える", "duel": "一騎打ち",
        "ambush": "伏兵、立つ", "skill": "秘技", "rescue": "救いの手", "trap_sprung": "罠にかかる", "rout": "崩れる隊", "rally": "立て直し", "steadied": "踏みとどまる",
        "defiance": "命令に背く", "trap_spotted": "罠を見破る", "relief": "加勢", "trapped": "塞がれた退路", "pincer": "二方向の攻め", "trap_set": "罠を張る",
        "wavering": "揺らぐ隊", "isolated": "孤立", "landmark": "要地を取る", "night_raid": "夜襲", "sighted": "敵影", "first_clash": "口火"}


def snap(src, stance=None):
    return {i: {"p": a["pos"], "n": a["troops"], "m": round(a["morale"]), "s": a["state"], "w": a["wounded"], "l": (stance or {}).get(i) == "ambush"}
            for i, a in src.items()}


def sight(now, side, turn):
    """その軍に見えている土地。森に潜む敵までは見えないので、敵の姿は別に seen で持つ。"""
    if not board.field:
        return None
    eyes = [(tuple(a["p"]), None) for i, a in now.items() if units[i]["side"] == side and a["s"] != "destroyed"]
    eyes.append((board.hq[side], board.field["hq_sight"]))
    bare = Board({**sc, "map": ["." * board.w] * board.h, "legend": {".": "plain"}}, cfg).set_turn(turn)
    return ["".join("1" if any(bare.can_see(p, {"pos": [x, y]}, r) for p, r in eyes) else "0" for x in range(board.w)) for y in range(board.h)]


def field(now, rec=None):
    if not board.field:
        return {}
    return {"seen": rec["seen"] if rec else {s: [] for s in SIDES}, "traps": rec["traps"] if rec else [], "sight": {s: sight(now, s, rec["turn"] if rec else 1) for s in SIDES}, "night": bool(rec and rec.get("night"))}


first = snap(units)
turns = [{"name": "開戦前", "title": "両軍、川を挟む", "text": text["序"], "ev": [], "fight": [], "after": first, **field(first)}]
for r in b["records"]:
    top = [e for i in r["highlights"] for e in r["events"] if e["id"] == i]
    if not told:  # 本文がない合戦では、出来事を多めに見せる
        top = sorted((e for e in r["events"] if e["drama"] >= 14), key=lambda e: -e["drama"])[:8]
    by_side = {s: {i for i, u in units.items() if u["side"] == s} for s in SIDES}
    now = snap(r["after"], {o["unit"]: o["action"] for s in SIDES for o in r["armies"][s]["orders"]})
    n = r["turn"]
    turns.append({"name": f"{clock_name(r)}　{turn_name(n)}" if clock_name(r) else turn_name(n), "hot": any(e["drama"] >= 45 for e in r["events"]), "hour": r.get("hour"), "tired": {i: c["fatigue"] for i, c in r.get("condition", {}).items()}, "title": titles.get(n) or (HEAD.get(top[0]["type"], "動き") if top else "静かな一刻"), "text": text.get(n, ""),
                  "ev": [[e["text"], [s for s in SIDES if _told(e, s, by_side[s], bool(board.field))]] for e in top],
                  "fight": [[*c["units"], c["melee"]] for c in r["clashes"]], "after": now, **field(now, r),
                  **({} if told else {"plans": {s: r["armies"][s]["plan"] for s in SIDES}})})
data = {"map": sc["map"], "height": sc.get("height"), "start": start, "marks": sc["landmarks"], "turns": turns, "review": text["総評"], "units": {i: {
    **{k: u[k] for k in ("name", "kana", "glyph", "side", "arm", "initial", "persona")}, "armname": cfg["arms"][u["arm"]]["name"],
    "trait": cfg["traits"][u["trait"]]["name"], "skill": u["skill"]["name"], "skilltext": u["skill"]["text"]} for i, u in units.items()}}
extra = "" if told else "戦況報告の本文はまだなく、両軍の策と記録の出来事をそのまま出しています。×印の丸は罠です。" + ("1ターンは1時間です。" if cfg.get("field", {}).get("calendar") else "")
page = (HERE / "template.html").read_text("utf-8")
for k, v in {"/*DIORAMA*/": (HERE / "diorama.js").read_text("utf-8") if board.field else "", "/*DATA*/": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"), "/*NAME*/": sc["name"], "/*SEED*/": str(b["seed"]), "/*EXTRA*/": extra}.items():
    page = page.replace(k, v)
(HERE / out).write_text(page, "utf-8")
print(f"作成: mockups/{out}")
