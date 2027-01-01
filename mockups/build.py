"""観戦画面を合戦の記録から作る。

python3 mockups/build.py battles/seed-58 [出力名] [最初に開くターン]
python3 mockups/build.py battles/live --site <フォルダー>   毎時進む合戦の画面（index.html と、開いたままの画面が読みに来る data.json、latest.json）
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cortegis.record import clock_name, load, load_battle, turn_name  # noqa: E402
from cortegis.report import read_narration  # noqa: E402

from cortegis.board import SIDES, Board  # noqa: E402
from cortegis.deploy import zone  # noqa: E402
from cortegis.view import _told  # noqa: E402

site = Path(sys.argv[3]) if sys.argv[2:3] == ["--site"] else None
if site:
    del sys.argv[2:]
folder, out = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "viewer.html"
start = int(sys.argv[3]) if len(sys.argv) > 3 else 12
b = load_battle(folder)
sc, cfg, units = b["scenario"], b["config"], b["initial"]["units"]
board = Board(sc, cfg)
told = (folder / "narration.md").exists()
text, titles = read_narration(folder / "narration.md") if told else ({"序": sc["description"], "総評": ""}, {})
# エージェントが采配した合戦では、命令を出した時の「読み」も載せる
councils = {c["turn"]: c for c in load(folder / "councils.json")} if (folder / "councils.json").exists() else {}
sparse = told and any(r["turn"] not in text for r in b["records"])  # 大きく動いた時刻だけの報告
HEAD = {"hq_captured": "本陣、落ちる", "army_broken": "決着", "timeup": "時間切れ", "hq_breach": "本陣に踏み込む", "destroyed": "一隊、潰える", "duel": "一騎打ち",
        "ambush": "伏兵、立つ", "skill": "秘技", "rescue": "救いの手", "trap_sprung": "罠にかかる", "rout": "崩れる隊", "rally": "立て直し", "steadied": "踏みとどまる",
        "defiance": "命令に背く", "trap_spotted": "罠を見破る", "relief": "加勢", "trapped": "塞がれた退路", "pincer": "二方向の攻め", "trap_set": "罠を張る",
        "wavering": "揺らぐ隊", "isolated": "孤立", "landmark": "要地を取る", "night_raid": "夜襲", "provoked": "挑発に乗る", "fire": "火の手", "burned": "炎の中", "decoy_exposed": "旗ばかり", "decoy_fooled": "欺かれる", "decoy_set": "見せ旗", "sighted": "敵影", "first_clash": "口火"}


def snap(src, stance=None):
    return {i: {"p": a["pos"], "n": a["troops"], "m": round(a["morale"]), "s": a["state"], "w": a["wounded"], "l": (stance or {}).get(i) in ("ambush", "hide")}
            for i, a in src.items()}


def sight(now, side, turn):
    """その軍に見えている土地。森に潜む敵までは見えないので、敵の姿は別に seen で持つ。"""
    if not board.field:
        return None
    eyes = [(tuple(a["p"]), None) for i, a in now.items() if units[i]["side"] == side and a["s"] != "destroyed"]
    eyes.append((board.hq[side], board.field["hq_sight"]))
    bare = Board({**sc, "map": ["." * board.w] * board.h, "legend": {".": "plain"}}, cfg).set_turn(turn)
    rows = ["".join("1" if any(bare.can_see(p, {"pos": [x, y]}, r) for p, r in eyes) else "0" for x in range(board.w)) for y in range(board.h)]
    return [f"{int(r, 2):x}" for r in rows]  # 1マス1ビットの16進にして軽くする


def field(now, rec=None):
    if not board.field:
        return {}
    return {"seen": rec["seen"] if rec else {s: [] for s in SIDES}, "traps": rec["traps"] if rec else [], "sight": {s: sight(now, s, rec["turn"] if rec else 1) for s in SIDES}, "night": bool(rec and rec.get("night")),
            **({k: rec[k] for k in ("fires", "burnt", "decoys", "fooled", "angry")} if rec and "decoys" in rec else {})}


def star(words, r):
    """報告の主役。いちばん多く名の出る、この刻に戦場にいた部隊。画面はここへ視点を移す。"""
    here = [i for i in units if r["before"][i]["state"] != "destroyed"]
    whole = "".join(v for v in text.values())
    call = lambda n: n[0] if n[0] + "隊" in whole else n[:2]  # 岬、灘、渚のような一字の姓
    top = "".join(e["text"] for e in r["events"] if e["drama"] >= 40)  # 同数なら、大きな出来事に関わったほう
    return max(here, key=lambda i: (words.count(call(units[i]["name"])), units[i]["name"] in top))


first = snap(units)
turns = [{"name": "開戦前", "title": "両軍、川を挟む", "text": text["序"], "ev": [], "fight": [], "after": first, **field(first)}]
if "deploy" in cfg:  # 布陣を選べる合戦では、開戦前に、置けた範囲と軍師の狙いを見せる
    turns[0]["zone"] = {s: sorted({p for a in cfg["arms"] for p in zone(sc, cfg, s, a)}) for s in SIDES}
    if (folder / "deploy.json").exists():
        turns[0]["plans"] = {s: f"{d['plan']}\n\n軍師の読み　{d['why']}" for s, d in load(folder / "deploy.json").items()}
for r in b["records"]:
    top = [e for i in r["highlights"] for e in r["events"] if e["id"] == i]
    if not told or sparse:  # 本文がない合戦では、出来事を多めに見せる
        top = sorted((e for e in r["events"] if e["drama"] >= 14), key=lambda e: -e["drama"])[:8]
    by_side = {s: {i for i, u in units.items() if u["side"] == s} for s in SIDES}
    now = snap(r["after"], {o["unit"]: o["action"] for s in SIDES for o in r["armies"][s]["orders"]})
    n = r["turn"]
    turns.append({"name": f"{clock_name(r)}　{turn_name(n)}" if clock_name(r) else turn_name(n), "star": star(text[n], r) if sparse and n in text else None, "hot": n in text if sparse else any(e["drama"] >= 45 for e in r["events"]), "hour": r.get("hour"), "tired": {i: c["fatigue"] for i, c in r.get("condition", {}).items()}, "title": titles.get(n) or (HEAD.get(top[0]["type"], "動き") if top else "静かな一刻"), "text": text.get(n, ""),
                  "ev": [[e["text"], [s for s in SIDES if _told(e, s, by_side[s], bool(board.field))]] for e in top],
                  "fight": [[*c["units"], c["melee"]] for c in r["clashes"]], "after": now, **field(now, r),
                  **({} if told and not sparse else {"plans": {s: r["armies"][s]["plan"] + (f"\n\n軍師の読み　{why}" if (why := councils.get(n, {}).get(s, {}).get("why")) else "") for s in SIDES}})})
if b.get("live"):
    start = len(turns) - 1
data = {"sparse": sparse, "live": {**b["live"], "over": bool(b["result"])} if b.get("live") else None, "map": sc["map"], "height": sc.get("height"), "start": start, "marks": sc["landmarks"], "turns": turns, "review": text["総評"], "units": {i: {
    **{k: u[k] for k in ("name", "kana", "glyph", "side", "arm", "initial", "persona")}, "armname": cfg["arms"][u["arm"]]["name"],
    "trait": cfg["traits"][u["trait"]]["name"], "skill": u["skill"]["name"], "skilltext": u["skill"]["text"]} for i, u in units.items()}}
extra = "大きく動いた時刻に戦況報告があります。「次の報告へ」で続きを読めます。" if sparse else "" if told else "戦況報告の本文はまだなく、両軍の策と記録の出来事をそのまま出しています。×印の丸は罠です。" + ("1ターンは1時間です。" if cfg.get("field", {}).get("calendar") else "")
if "deploy" in cfg:
    extra += f"開戦前の地図の白と朱の線は、各軍が隊を置けた範囲です（本陣から最大{cfg['deploy']['radius']}マス、1マスは約1km）。"
page = (HERE / "template.html").read_text("utf-8")
for k, v in {"/*DIORAMA*/": (HERE / "diorama.js").read_text("utf-8") if board.field else "", "/*DATA*/": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"), "/*NAME*/": sc["name"] + ("（AI軍師の対決）" if councils else ""), "/*SEED*/": str(b["seed"]), "/*EXTRA*/": extra}.items():
    page = page.replace(k, v)
if site:
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text(page, "utf-8")
    (site / "data.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (site / "latest.json").write_text(json.dumps({"turn": len(turns) - 1}), "utf-8")
    print(f"作成: {site}")
else:
    (HERE / out).write_text(page, "utf-8")
    print(f"作成: mockups/{out}")
