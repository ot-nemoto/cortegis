"""多数の合戦を並列に走らせて集計する。"""
import collections
import copy
from concurrent.futures import ProcessPoolExecutor

from .board import SIDES, foe
from .runner import run_battle

HOW = {"hq_captured": "本陣制圧", "army_broken": "敵軍壊滅", "timeup": "時間切れ判定"}
EVENTS = {"rout": "壊走", "destroyed": "潰滅", "rally": "壊走からの復帰", "steadied": "壊走寸前からの持ち直し", "rescue": "救出", "relief": "加勢",
          "pincer": "挟撃", "isolated": "孤立", "trapped": "退路を塞がれる", "duel": "一騎打ち", "defiance": "性格による命令違反", "skill": "スキル発動", "ambush": "伏兵の奇襲", "trap_sprung": "罠にかかる", "night_raid": "夜襲", "provoked": "挑発が効く", "decoy_exposed": "見せ旗が見破られる", "fire": "火計", "burned": "火に巻かれる",
          "invalid_order": "不正な命令"}


def _one(job):
    scenario, cfg, seed = job
    b = run_battle(scenario, cfg, seed)
    r = b["final"]["result"]
    ev = [e for t in b["records"] for e in t["events"]]
    return {"seed": seed, "winner": r["winner"], "how": r["how"], "turns": r["turn"], "score": b["final"]["score"],
            "events": dict(collections.Counter(e["type"] for e in ev)),
            "skills": dict(collections.Counter(e["skill"] for e in ev if e["type"] == "skill")),
            "remaining": {i: u["troops"] for i, u in b["final"]["units"].items()}}


def run_many(jobs, workers=None):
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_one, jobs, chunksize=5))


def summarize(rows, scenario):
    n = len(rows)
    turns = sorted(r["turns"] for r in rows)
    skills = collections.Counter({u["skill"]["name"]: 0 for s in SIDES for u in scenario["armies"][s]["units"]})
    events = collections.Counter()
    for r in rows:
        skills.update(r["skills"])
        events.update(r["events"])
    return {"battles": n, "wins": {s: sum(r["winner"] == s for r in rows) for s in SIDES}, "draws": sum(r["winner"] is None for r in rows),
            "endings": {k: sum(r["how"] == k for r in rows) for k in HOW},
            "turns": {"average": round(sum(turns) / n, 2), "min": turns[0], "median": turns[n // 2], "max": turns[-1]},
            "skills_total": sum(skills.values()), "skills_per_battle": round(sum(skills.values()) / n, 2), "skills": dict(skills),
            "battles_without_skill": sum(not r["skills"] for r in rows),
            "events_per_battle": {k: round(events[k] / n, 2) for k in EVENTS}}


def markdown(s, scenario, seeds):
    n, name = s["battles"], {x: scenario["armies"][x]["name"] for x in SIDES}
    out = [f"# {n}合戦の集計", "", f"乱数の種 {seeds[0]}〜{seeds[-1]}。両軍とも仮の軍師。`python -m cortegis batch`（戦場は `--scenario` で指定）で作り直せる。", "",
           "| 項目 | 値 |", "|---|---|"]
    out += [f"| {name[x]}の勝ち | {s['wins'][x]}（{s['wins'][x] / n:.1%}） |" for x in SIDES]
    out.append(f"| 引き分け | {s['draws']} |")
    out += [f"| 決着: {HOW[k]} | {v}（{v / n:.1%}） |" for k, v in s["endings"].items()]
    t = s["turns"]
    out += [f"| 平均ターン数 | {t['average']}（最短{t['min']}、中央値{t['median']}、最長{t['max']}） |",
            f"| スキル発動 | 計{s['skills_total']}回、1合戦あたり{s['skills_per_battle']}回 |",
            f"| スキルが一度も出なかった合戦 | {s['battles_without_skill']} |", ""]
    worst = max(s["wins"].values()) / n
    out += [f"- 勝率の偏り: {'合格' if worst <= 0.6 else '要調整'}（多い側で{worst:.1%}、基準は60%以下）",
            f"- 時間切れ: {'合格' if s['endings']['timeup'] <= n / 2 else '要調整'}（{s['endings']['timeup'] / n:.1%}、基準は50%以下）", "",
            "## スキル別の発動回数", "", "| 部隊長 | スキル | 回数 |", "|---|---|---|"]
    for x in SIDES:
        out += [f"| {u['name']} | {u['skill']['name']} | {s['skills'][u['skill']['name']]} |" for u in scenario["armies"][x]["units"]]
    out += ["", "## ドラマの出来事（1合戦あたりの平均回数）", "", "| 出来事 | 回数 |", "|---|---|"]
    out += [f"| {EVENTS[k]} | {v} |" for k, v in s["events_per_battle"].items() if v or k == "invalid_order"]
    return "\n".join(out) + "\n"


def variants(scenario, cfg):
    """「何が勝敗を決めるか」を見るため、片方の軍だけ条件を変えた盤面を作る。"""
    def change(side, fn, base=None):
        sc = copy.deepcopy(base or scenario)
        for u in sc["armies"][side]["units"]:
            fn(u)
        return sc

    def troops(rate):
        return lambda u: u.update(troops=int(u["troops"] * rate))

    def stats(v):
        return lambda u: u.update(valor=v, command=v, wit=v)

    def no_skill(u):
        u["skill"]["chance"] = 0

    out = {"基準": {s: scenario for s in SIDES}}
    for label, fn in (("兵力を10%増やす", troops(1.1)), ("兵力を20%増やす", troops(1.2)), ("能力をすべて100にする", stats(100)), ("スキルを封じる", no_skill)):
        out[label] = {s: change(s, fn) for s in SIDES}
    out["能力差を最大にする（全員100対全員0）"] = {s: change(foe(s), stats(0), change(s, stats(100))) for s in SIDES}
    return out


def sensitivity(scenario, cfg, seeds, workers=None):
    """各条件を東西の両方で試し、条件を変えた側の勝率を平均する（東西の偏りを打ち消すため）。"""
    vs = variants(scenario, cfg)
    jobs = [(sc, cfg, seed) for v in vs.values() for sc in v.values() for seed in seeds]
    rows, out, k = run_many(jobs, workers), {}, len(seeds)
    for i, label in enumerate(vs):
        part = {}
        for j, s in enumerate(SIDES):
            chunk = rows[(2 * i + j) * k:(2 * i + j + 1) * k]
            part[s] = sum(r["winner"] == s for r in chunk) / k
        out[label] = {"west": round(part["west"], 3), "east": round(part["east"], 3), "average": round(sum(part.values()) / 2, 3)}
    return out
