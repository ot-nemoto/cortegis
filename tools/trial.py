"""ノウハウの効き目を試す。隔離した軍師どうしを、三つの小さな戦場で東西を入れ替えて戦わせる。

  python3 tools/trial.py run <保存先> --a knowhow/v1.md [--b knowhow/v0.md] [--seeds 4]   a と b を戦わせる（--b を省くとノウハウなし。戦数は 種の数×6）
  python3 tools/trial.py sum <保存先>                                         結果をまとめる

軍師は、空のフォルダーで動く道具なしの `claude -p`。ファイルもネットも見られず、ここで渡す文だけを読む。
渡したノウハウには一戦ごとに違う目印を入れ、相手側の文や返答に出たら、その対戦を無効にする。
"""
import argparse
import json
import re
import secrets
import statistics
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import duel  # noqa: E402
from cortegis.board import SIDES, Board, foe  # noqa: E402
from cortegis.record import dump, load, load_battle, load_setting  # noqa: E402

FIELDS = ("sewatari", "miyama", "hirono")  # hirono は試すだけ。ここでの戦はノウハウ作りに使わない
ROLE = "あなたは合戦の軍師。渡された説明書と盤面だけをもとに自軍を指揮し、勝利を目指す。返事は、説明書にある形のJSONを一つだけ書く。前置きや解説は書かない。"
ASK = """
## 道のりの見積もり
命令書の代わりに `{"ask": [["部隊ID", x, y], ...]}` （12件まで）と返すと、行軍にかかる時間の見込みを答える。一つの盤面につき一度だけ。要らなければ、すぐに命令書を返してよい。
"""


class Limit(RuntimeError):
    """利用上限に達した。もう一度試しても無駄なので、すべての対戦を止める。"""


class Agent:
    """一人の軍師。対戦が終わるまで同じ会話を続ける。"""

    def __init__(self, log, role=ROLE):
        self.log, self.tokens, self.about = log, Counter(), {}
        self.home = tempfile.TemporaryDirectory(prefix="camp")
        self.p = subprocess.Popen(
            ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config",
             "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--system-prompt", role],
            cwd=self.home.name, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def say(self, text):
        self.log.append({"to": text})
        self.p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        clock = threading.Timer(900, self.p.kill)
        clock.start()
        try:
            for line in self.p.stdout:
                m = json.loads(line)
                if m.get("type") == "system" and m.get("subtype") == "init":
                    self.about = {"tools": m.get("tools"), "mcp": m.get("mcp_servers")}
                    if m.get("tools") or m.get("mcp_servers"):
                        raise RuntimeError(f"軍師に道具が渡っている: {self.about}")
                if m.get("type") == "result":
                    if m.get("is_error") and "limit" in str(m.get("result")).lower():
                        raise Limit(str(m["result"])[:200])
                    if m.get("is_error"):
                        raise RuntimeError(f"軍師の返答に失敗: {str(m.get('result'))[:200]}")
                    self.tokens.update({k: v for k, v in m["usage"].items() if isinstance(v, int)})
                    self.log.append({"from": m["result"]})
                    return m["result"]
        finally:
            clock.cancel()
        raise RuntimeError("軍師の返答が途切れた")

    def close(self):
        self.p.stdin.close()
        self.p.wait(30)
        self.home.cleanup()


def read(text):
    """返事からJSONを取り出す。読めなければ None。"""
    a, b = text.find("{"), text.rfind("}")
    try:
        r = json.loads(text[a:b + 1])
        return r if isinstance(r, dict) else None
    except ValueError:
        return None


def leaks(mark, notes, log):
    """相手側の会話に、目印かノウハウの文がまぎれていないか。"""
    said = "\n".join(x for e in log for x in e.values())
    return [x for x in [mark, *(ln.strip("-# *").strip() for ln in notes.splitlines())] if len(x) >= 12 and x in said]


def play(field, seed, notes, save, until=None):
    """一戦。notes は {軍: ノウハウの文か空}。"""
    cfg, sc = load_setting(ROOT / "config/balance.json", ROOT / f"config/scenario_trial_{field}.json")
    logs, mark = {s: [] for s in SIDES}, {s: "目印" + secrets.token_hex(8) for s in SIDES}
    who = {s: Agent(logs[s]) for s in SIDES}
    board = Board(sc, cfg)
    lock = threading.Lock()

    def turn(s, k, text, flaws, view):
        if k == 1:
            book = f"\n# これまでの戦から得たノウハウ\n\n{notes[s]}\n\n（この控えの{mark[s]}。命令書には書かない）\n" if notes[s] else ""
            text = duel.brief(sc, cfg, s) + ASK + book + "\n---\n\n" + text
        r = read(who[s].say(text + "\n\n命令書を返すこと。"))
        if r and "ask" in r and "orders" not in r:
            now, out = duel.now(view), []
            for q in (r["ask"] if isinstance(r["ask"], list) else [])[:12]:
                try:
                    with lock:
                        out.append(f"- {q[0]} → ({q[1]},{q[2]}): " + duel.route(board, now, s, q[0], (int(q[1]), int(q[2]))))
                except (IndexError, TypeError, ValueError):
                    out.append(f"- {q}: 読めない")
            r = read(who[s].say("\n".join(out) + "\n\n命令書を返すこと。"))
        bad = flaws(s, r)
        if bad:  # 書き直しは一度だけ
            r = read(who[s].say("命令書に不備がある。直した命令書の全体を返すこと（次は不備のある隊だけ待機になる）\n" + "\n".join(bad)))
            bad = flaws(s, r)
        return {} if bad and "形式" in bad[0] else r

    def ask(k, texts, flaws, views):
        with ThreadPoolExecutor(2) as ex:
            got = {s: ex.submit(turn, s, k, texts[s], flaws, views[s]) for s in SIDES}
            return {s: got[s].result() for s in SIDES}

    try:
        state, last, _ = duel.fight(sc, cfg, seed, until or cfg["max_turns"], ask, duel.keep(save, sc, cfg))
    finally:
        for a in who.values():
            a.p.poll() is None and a.close()
    found = {s: leaks(mark[foe(s)], notes[foe(s)], logs[s]) for s in SIDES if notes[foe(s)] and notes[foe(s)] != notes[s]}
    if any(found.values()):
        raise RuntimeError(f"ノウハウが相手側に漏れた。この対戦は無効: {found}")
    if any(re.search(r"[\w.+-]+@[\w-]+\.\w+", e.get("from", "")) for s in SIDES for e in logs[s]):
        raise RuntimeError("軍師の返答に連絡先らしい文字がある。保存した記録を確かめること")
    return state, logs, {s: dict(who[s].tokens) for s in SIDES}


def run(save, a, b, seeds):
    save = Path(save)
    save.mkdir(parents=True, exist_ok=True)
    text = {"a": Path(a).read_text("utf-8"), "b": Path(b).read_text("utf-8") if b else ""}
    plan = load(save / "plan.json") if (save / "plan.json").exists() else {
        "a": Path(a).stem, "b": Path(b).stem if b else "なし", "seeds": {f: [secrets.randbelow(10**6) for _ in range(seeds)] for f in FIELDS}}
    dump(save / "plan.json", plan)  # 種は戦う前に決めて残す

    stop = threading.Event()

    def one(job):
        field, n, west = job
        name = f"{field}{n + 1}-{west}_west"
        if (save / name / "done.json").exists():
            return name, "済み"
        if stop.is_set():
            return name, "まだ（上限で止めた）"
        side = {"west": west, "east": "b" if west == "a" else "a"}
        for tries in range(1, 4):
            try:
                state, logs, tokens = play(field, plan["seeds"][field][n], {s: text[side[s]] for s in SIDES}, save / name)
                break
            except Limit as err:
                stop.set()
                return name, f"上限で止まった。同じ命令で続きから始められる: {err}"
            except RuntimeError as err:
                print(name, f"{tries}回目の失敗", err, flush=True)
                if tries == 3 or "漏れた" in str(err) or "連絡先" in str(err):
                    return name, str(err)
        private = Path(tempfile.gettempdir()) / "trial-logs" / save.name
        private.mkdir(parents=True, exist_ok=True)
        dump(private / f"{name}.json", logs)  # 渡した文のすべて。リポジトリには入れない
        dump(save / name / "done.json", {"side": side, "tries": tries, "tokens": tokens, "leak": False})
        return name, state["result"]["text"]
    with ThreadPoolExecutor(6) as ex:
        for r in ex.map(one, [(f, n, w) for n in range(len(plan["seeds"][FIELDS[0]])) for f in FIELDS for w in ("a", "b")]):
            print(*r, flush=True)


def measure(folder):
    """一戦を a と b の数字にする。"""
    b, d = load_battle(folder), load(Path(folder) / "done.json")
    out, unit = {}, b["final"]["units"]
    side_of = {i: u["side"] for i, u in unit.items()}
    ev = [e for r in b["records"] for e in r["events"]]
    for s in SIDES:
        c = Counter()
        for e in ev:
            t = e["type"]
            c["罠を張った"] += t == "trap_set" and e["side"] == s
            c["罠にかけた"] += t == "trap_sprung" and side_of[e["by"]] == s
            c["挑発が効いた"] += t == "provoked" and side_of[e["by"]] == s
            c["挑発が外れた"] += t == "provoke_failed" and side_of[e["unit"]] == s
            c["奇襲"] += t == "ambush" and side_of[e["attackers"][0]] == s
            c["夜襲"] += t == "night_raid" and side_of[e["unit"]] == s
            c["火計"] += t == "fire" and side_of.get(e["unit"]) == s
            c["壊走した"] += t == "rout" and side_of[e["unit"]] == s
            c["潰滅した"] += t == "destroyed" and side_of[e["unit"]] == s
            c["不正な命令"] += t == "invalid_order" and e["side"] == s
        for r in b["records"]:
            for x in r["order_results"]:
                if x["side"] == s:
                    c["命令"] += 1
                    c["成就"] += x["outcome"] == "成就"
        out[d["side"][s]] = {**b["score"][s], "side": s, "win": b["result"]["winner"] == s, "count": dict(c)}
    return {"turns": b["turns"], "how": b["result"]["how"], "text": b["result"]["text"], "draw": b["result"]["winner"] is None, **out}


def summary(save):
    save = Path(save)
    plan, rows = load(save / "plan.json"), {}
    for f in FIELDS:
        for done in sorted(save.glob(f"{f}*/done.json")):
            rows[done.parent.name] = measure(done.parent)
    dump(save / "summary.json", {"plan": plan, "battles": rows})
    print(f"{plan['a']} 対 {plan['b']}　{len(rows)}戦　{sum(r['a']['win'] for r in rows.values())}勝{sum(r['b']['win'] for r in rows.values())}敗{sum(r['draw'] for r in rows.values())}分")
    for k, r in rows.items():
        print(f"- {k}: {'○' if r['a']['win'] else '△' if r['draw'] else '●'} {r['how']} {r['turns']}T 兵 {r['a']['troops']:.1%} 対 {r['b']['troops']:.1%} 接近 {r['a']['approach']:.0%} 対 {r['b']['approach']:.0%}")
    for label, key in (("判定値", "total"), ("残る兵", "troops"), ("接近度", "approach")):
        pairs = {}  # 同じ種で東西を入れ替えた2戦を一組として平均する。軍や地形の偏りが消え、組どうしは独立になる
        for k, r in rows.items():
            pairs.setdefault(k.split("-")[0], []).append(r["a"][key] - r["b"][key])
        gap = [statistics.mean(v) for v in pairs.values()]
        if len(gap) > 1:
            print(f"{label}の差の平均 {statistics.mean(gap):+.1%}（平均の誤差 ±{statistics.stdev(gap) / len(gap) ** 0.5:.1%}、{len(gap)}組）")
    for side in "ab":
        c = Counter()
        for r in rows.values():
            c.update(r[side]["count"])
        print(plan[side], dict(c))
    for f in FIELDS:
        part = [r for k, r in rows.items() if k.startswith(f)]
        if part:
            print(f"{f}: {sum(r['a']['win'] for r in part)}勝{sum(r['b']['win'] for r in part)}敗{sum(r['draw'] for r in part)}分 判定値の差 {statistics.mean(r['a']['total'] - r['b']['total'] for r in part):+.1%}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "sum"])
    p.add_argument("save"), p.add_argument("--a"), p.add_argument("--b"), p.add_argument("--seeds", type=int, default=2)
    o = p.parse_args()
    if o.cmd == "run":
        run(o.save, o.a, o.b, o.seeds)
    summary(o.save)
