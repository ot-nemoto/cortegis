"""合戦の記録をJSONで保存し、読み戻す。digest は人（と将来のAI）が読むための事実だけの抜き書き。"""
import json
from pathlib import Path

from .board import SIDES, merge
from .draw import draw_map, roster
from .engine import ACTION_NAME, STATE_NAME

KANJI = "〇一二三四五六七八九"


def turn_name(n):
    if n >= 100:
        rest = turn_name(n - 100)[1:-1] if n > 100 else ""
        return f"第百{rest}刻"
    if n < 10:
        return f"第{KANJI[n]}刻"
    tens = ("" if n < 20 else KANJI[n // 10]) + "十"
    return f"第{tens}{KANJI[n % 10] if n % 10 else ''}刻"


def clock_name(r):
    """「二日目 午前七時」のような時刻。昼夜のない戦場では空。"""
    if "hour" not in r:
        return ""
    h = r["hour"]
    part = "未明" if h < 5 else "朝" if h < 10 else "昼" if h < 16 else "夕" if h < 19 else "夜"
    return f"{KANJI[r['day']]}日目 {part}{(h - 1) % 12 + 1}時"


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_setting(config, scenario):
    """設定とシナリオを読む。シナリオは extends で別の戦場を引き継ぎ、balance の順に数値を上書きできる。"""
    path = Path(scenario)
    sc = load(path)
    if "extends" in sc:
        sc = merge(load(path.parent / sc.pop("extends")), sc)
    cfg, extra = load(config), sc.get("balance", [])
    for name in [extra] if isinstance(extra, str) else extra:
        cfg = merge(cfg, load(path.parent / name))
    return cfg, sc


def save_battle(out, battle, scenario, cfg):
    out = Path(out)
    (out / "turns").mkdir(parents=True, exist_ok=True)
    for old in (out / "turns").glob("turn_*.json"):
        old.unlink()
    f = battle["final"]
    dump(out / "battle.json", {
        "format": 1, "scenario": scenario, "config": cfg, "seed": f["seed"], "strategists": battle["strategists"],
        "turns": f["turn"], "result": f["result"], "score": f.get("score"), "initial": battle["initial"], "final": f,
        "rivalries": f["rivalries"], **({"live": battle["live"]} if "live" in battle else {})})
    for r in battle["records"]:
        dump(out / "turns" / f"turn_{r['turn']:02d}.json", r)
    (out / "digest.md").write_text(digest(load_battle(out)), encoding="utf-8")


def load_battle(path):
    path = Path(path)
    b = load(path / "battle.json")
    b["records"] = [load(p) for p in sorted((path / "turns").glob("turn_*.json"), key=lambda p: (len(p.stem), p.stem))]
    return b


def unit_line(u, a):
    lost = a.get("lost")
    return (f"{u['name']}（{a['place']}）兵{a['troops']} 士気{a['morale']:.0f} {STATE_NAME[a['state']]}"
            + ("・負傷" if a["wounded"] else "") + (f" 損害{lost}" if lost else ""))


def digest(b):
    units, sc = b["initial"]["units"], b["scenario"]
    out = [f"# {sc['name']} 記録の抜き書き（種 {b['seed']}）", "", "JSONの記録から自動で作った、事実だけの一覧。★は見どころ候補。", ""]
    for r in b["records"]:
        out += [f"## {turn_name(r['turn'])} {clock_name(r)}".rstrip(), ""]
        for s in SIDES:
            out.append(f"- {sc['armies'][s]['name']}の作戦: {r['armies'][s]['plan']}")
        out += ["", "命令と結果", ""]
        for x in r["order_results"]:
            out.append(f"- {x['name']}: {ACTION_NAME[x['action']]}「{x['aim']}」→ {x['outcome']}。{x['note']}")
        out += ["", "出来事", ""]
        for e in r["events"]:
            out.append(f"- {'★' if e['id'] in r['highlights'] else ''}[{e['type']}] {e['text']}")
        for c in r["clashes"]:
            a, z = c["units"]
            out.append(f"- [{'交戦' if c['melee'] else '射撃'}] {c['names'][0]}→{c['damage_by'][a]}／{c['names'][1]}→{c['damage_by'][z]}")
        out += ["", "ターン終了時", ""]
        for i, a in r["after"].items():
            if r["before"][i]["state"] != "destroyed":
                moved = "" if a["pos"] == r["before"][i]["pos"] else "（移動）"
                out.append(f"- {unit_line(units[i], a)}{moved} ←兵{r['before'][i]['troops']}")
        out += ["", "```", draw_map(sc, units, r["after"]), "```", ""]
    out += ["## 決着", "", b["result"]["text"] if b["result"] else "まだ決着していない。", "", "## 主な対戦履歴", ""]
    for v in sorted(b["rivalries"].values(), key=lambda v: -sum(v["damage"].values()))[:10]:
        (i, x), (j, y) = v["names"].items()
        duel = "".join(f"、一騎打ち{turn_name(d['turn'])}（{'引き分け' if not d['winner'] else v['names'][d['winner']] + 'の勝ち'}）" for d in v["duels"])
        rout = "".join(f"、{turn_name(d['turn'])}に{v['names'][d['winner']]}が{'破る' if d['how'] == 'routed' else '潰滅させる'}" for d in v["routs"])
        out.append(f"- {x}×{y}: 交戦{len(v['turns'])}回、{x}が与えた損害{v['damage'][i]}、{y}が与えた損害{v['damage'][j]}{duel}{rout}")
    out += ["", "## 最終の兵力", "", roster(sc, units, b["records"][-1]["after"] if b["records"] else b["initial"]["units"]), ""]
    return "\n".join(out)
