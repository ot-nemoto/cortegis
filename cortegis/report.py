"""語りの文章（narration.md）に戦況図を付けて report.md に組み、記録との食い違いを機械で調べる。

narration.md は「## 1」「## 2」…と「## 序」「## 総評」「## 最も印象に残った部隊長」の見出しで区切る。
文章を誰が書いたか（人・Claude・将来のAPI）は問わない。
"""
import re
from pathlib import Path

from .draw import LEGEND, draw_map, roster
from .engine import STATE_NAME
from .record import clock_name, load_battle, turn_name

SPECIAL = ["序", "総評", "最も印象に残った部隊長"]


def read_narration(path):
    parts, key, titles = {}, None, {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\S+)\s*(.*)$", line)
        if m:
            key = int(m[1]) if m[1].isdigit() else m[1]
            parts[key], titles[key] = [], m[2]
        elif key is not None:
            parts[key].append(line)
    return {k: "\n".join(v).strip() for k, v in parts.items()}, titles


def build(folder):
    folder = Path(folder)
    b = load_battle(folder)
    text, titles = read_narration(folder / "narration.md")
    sc, units = b["scenario"], b["initial"]["units"]
    start = {i: {k: u[k] for k in ("pos", "troops", "morale", "state")} for i, u in units.items()}
    out = [f"# {sc['name']}　戦況報告", "", text.get("序", ""), "", "## 開戦前の布陣", "", "```", draw_map(sc, units, start), "```", "", f"図の見方: {LEGEND}", ""]
    out += ["| 軍 | 部隊長 | 兵種 | 性格 | 固有スキル |", "|---|---|---|---|---|"]
    for u in units.values():
        out.append(f"| {sc['armies'][u['side']]['name']} | {u['name']}（{u['kana']}） | {b['config']['arms'][u['arm']]['name']} | "
                   f"{b['config']['traits'][u['trait']]['name']} | {u['skill']['name']} |")
    out.append("")
    sparse = any(r["turn"] not in text for r in b["records"])
    if sparse:
        out += ["大きく動いた時刻だけの報告。あいだの時刻は digest.md にある。", ""]
    for r in b["records"]:
        n = r["turn"]
        if sparse and n not in text:
            continue
        out += [f"## {clock_name(r)}　{turn_name(n)}　{titles.get(n, '')}".replace("## 　", "## ").rstrip("　"), "", text.get(n, "（報告なし）"), "", "```", draw_map(sc, units, r["after"]), "```", "",
                roster(sc, units, r["after"]), ""]
    out += ["## 決着", "", b["result"]["text"] + "。", ""]
    for k in SPECIAL[1:]:
        out += [f"## {k}", "", text.get(k, "（未記入）"), ""]
    (folder / "report.md").write_text("\n".join(out), encoding="utf-8")
    return folder / "report.md"


def check(folder):
    """機械で分かる食い違いだけを拾う。文意の確認は人かAIの読み直しで行う。"""
    b = load_battle(folder)
    text, _ = read_narration(Path(folder) / "narration.md")
    units, bad = b["initial"]["units"], []
    skills = [u["skill"]["name"] for u in units.values()]
    keyword = {"一騎打ち": ("duel",), "孤立": ("isolated",), "挟み撃ち": ("pincer",), "挟撃": ("pincer",), "潰滅": ("destroyed", "army_broken"),
               "負傷": ("duel",), "手傷": ("duel",)}
    spans, first = {}, 0  # 飛び飛びの報告は、前の報告のあとからそのターンまでを受け持つ
    for n in sorted(k for k in text if isinstance(k, int)):
        spans[n], first = b["records"][first:n], n
    sparse = len(spans) < len(b["records"])
    types = set()  # これまでに起きた出来事の種類。前のターンの振り返りは食い違いとしない
    for r in b["records"]:
        n, t = r["turn"], text.get(r["turn"], "")
        if sparse and n not in spans:
            types |= {e["type"] for e in r["events"]}
            continue
        span = spans[n] if sparse else [r]
        story = "".join(e["text"] for x in span for e in x["events"])
        if sparse:  # 軍師が作戦で名を挙げた相手は、去ったあとでも語ってよい
            plans = "".join(a["plan"] for x in span for a in x["armies"].values())
            story += "".join(u["name"] for u in units.values() if u["name"][:2] in plans)
        size = len(re.sub(r"\s", "", t))
        if not 200 <= size <= 300:
            bad.append(f"{turn_name(n)}: 文字数が{size}字")
        types |= {e["type"] for e in r["events"]}
        fired = {e["skill"] for x in span for e in x["events"] if e["type"] == "skill"}
        for name in skills:  # スキルは発動したターンにだけ書く
            if name in t and name not in fired:
                bad.append(f"{turn_name(n)}: 発動していないスキル「{name}」")
        for name in fired:
            if name not in t:
                bad.append(f"{turn_name(n)}: 発動したスキル「{name}」に触れていない（見落としの疑い）")
        for word, kinds in keyword.items():
            if word in t and not types & set(kinds):
                bad.append(f"{turn_name(n)}: 「{word}」にあたる出来事が記録にない")
        for i, u in units.items():
            if (u["name"] in t or u["name"][:2] in t) and span[0]["before"][i]["state"] == "destroyed" and u["name"] not in story:
                bad.append(f"{turn_name(n)}: すでに潰滅した{u['name']}が登場")
        known = set().union(*map(numbers, span))
        if sparse:  # 何刻かにまたがる損害と、両軍の兵の合計も事実として扱う
            for i in units:
                line = [span[0]["before"][i]["troops"]] + [x["after"][i]["troops"] for x in span]
                known |= {a - c for k, a in enumerate(line) for c in line[k:]}
            known |= {sum(r["after"][i]["troops"] for i, u in units.items() if u["side"] == s) for s in ("west", "east")}
        for v in re.findall(r"\d+", t):
            if int(v) not in known:
                bad.append(f"{turn_name(n)}: 数字{v}が記録に見当たらない")
    for k in SPECIAL:
        if not text.get(k):
            bad.append(f"「{k}」がない")
    return bad


def numbers(r):
    """そのターンの記録に現れる数。兵力・損害・士気と、出来事の文中の数。"""
    out = set()
    for a in list(r["before"].values()) + list(r["after"].values()):
        out |= {a["troops"], round(a["morale"])}
    for i, a in r["after"].items():
        out.add(r["before"][i]["troops"] - a["troops"])
    for c in r["clashes"]:
        out |= set(c["damage_by"].values())
    for e in r["events"]:
        out |= {int(v) for v in re.findall(r"\d+", e["text"])}
    return out
