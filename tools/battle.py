"""隔離した二人の軍師に、仕様だけを渡して合戦を一つ戦わせる。

  python3 tools/battle.py <保存先> [--scenario config/scenario_yatsudani_free.json] [--west 堅守] [--east 奇策]

流儀（config/styles.json）を付けると、その軍の軍師の説明書にだけ書き足す。相手の流儀は知らせない。

途中で止まっても、同じ命令で続きから始められる。それまでの命令書で同じ所まで進め直し、軍師には自軍の戦の記録を渡す。
長い戦では、一定の回数ごとに軍師の会話を新しくする。引き継ぐのは、その軍に知らされた出来事と、自分の作戦だけ。
"""
import argparse
import json
import re
import secrets
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import duel  # noqa: E402
import trial  # noqa: E402
from cortegis.board import SIDES, Board  # noqa: E402
from cortegis.deploy import place, request  # noqa: E402
from cortegis.record import dump, load, load_setting  # noqa: E402

STYLES = ROOT / "config/styles.json"
RENEW = 20  # 何回の命令ごとに会話を新しくするか


def told(text):
    """盤面の文のうち、前の命令のあとに起きたことの部分。"""
    hit = re.search(r"^## [^\n]*起きた[^\n]*\n(.*?)(?=^## )", text, re.S | re.M)
    return hit.group(1).strip() if hit else ""


def memory(past):
    """会話を新しくした軍師に渡す、自軍の戦の記録。"""
    out = ["# これまでの自軍の記録", "", "あなたはこの戦を初めから指揮している。次は、知らされた出来事と、あなたが立てた作戦。", ""]
    for p in past:
        out += [p["when"], p["told"], f"作戦: {p['plan']}", f"読み: {p['why']}", ""]
    return "\n".join(out)


def play(sc, cfg, save, make=trial.Agent, styles=None):
    save = Path(save)
    plan = save / "plan.json"
    old = load(plan) if plan.exists() else {}
    seed = old["seed"] if old else secrets.randbelow(10**6)
    styles = old.get("styles", {}) if old else {s: n for s, n in (styles or {}).items() if n}  # 続きは、始めた時の流儀のまま
    creed = {s: f"\n## あなたの流儀: {n}\n{load(STYLES)[n]}\n勝利を目指しつつ、判断に迷う所ではこの流儀に従う。\n" for s, n in styles.items()}
    save.mkdir(parents=True, exist_ok=True)
    dump(plan, {"scenario": sc["id"], "rules": cfg["rules"], "seed": seed, "brief": "仕様と流儀" if styles else "仕様のみ", "styles": styles})
    done = load(save / "councils.json") if (save / "councils.json").exists() else []
    spent = Counter(load(save / "tokens.json")) if (save / "tokens.json").exists() else Counter()
    logs, who, past = {s: [] for s in SIDES}, {}, {s: [] for s in SIDES}
    board, lock = Board(sc, cfg), threading.Lock()

    def speak(s, text):
        before = Counter(who[s].tokens)
        try:
            return trial.read(who[s].say(text))
        finally:
            with lock:
                spent.update(Counter(who[s].tokens) - before)

    def turn(s, k, text, flaws, view):
        if s not in who or k > 1 and (k - 1) % RENEW == 0:
            if s in who:
                who[s].close()
            who[s] = make(logs[s])
            text = duel.brief(sc, cfg, s) + creed.get(s, "") + trial.ASK + "\n---\n\n" + (memory(past[s]) + "\n---\n\n" if past[s] else "") + text
        r = speak(s, text + "\n\n命令書を返すこと。")
        if r and "ask" in r and "orders" not in r:
            now, out = duel.now(view), []
            for q in (r["ask"] if isinstance(r["ask"], list) else [])[:12]:
                try:
                    with lock:
                        out.append(f"- {q[0]} → ({q[1]},{q[2]}): " + duel.route(board, now, s, q[0], (int(q[1]), int(q[2]))))
                except (IndexError, TypeError, ValueError):
                    out.append(f"- {q}: 読めない")
            r = speak(s, "\n".join(out) + "\n\n命令書を返すこと。")
        bad = flaws(s, r)
        if bad:  # 書き直しは一度だけ
            r = speak(s, "命令書に不備がある。直した命令書の全体を返すこと（次は不備のある隊だけ待機になる）\n" + "\n".join(bad))
            bad = flaws(s, r)
        return {} if bad and "形式" in bad[0] else r

    def camp(s):
        """開戦前の布陣を軍師に選ばせる。書き直しは一度だけ。"""
        who[s] = make(logs[s])
        r = speak(s, duel.brief(sc, cfg, s) + creed.get(s, "") + trial.ASK + "\n---\n\n" + request(sc, cfg, s)) or {}
        bad = place(sc, cfg, s, r.get("place"))[1]
        if bad:
            r = speak(s, "布陣に不備がある。直した全隊の布陣を、同じ形で返すこと（次は不備のある隊だけ仮の場所になる）\n" + "\n".join(bad)) or r
        return {"plan": str(r.get("plan", "")), "why": str(r.get("why", "")), "place": r.get("place")}

    def ask(k, texts, flaws, views):
        if k <= len(done):
            got = {s: done[k - 1][s] for s in SIDES}
        else:
            with ThreadPoolExecutor(2) as ex:
                wait = {s: ex.submit(turn, s, k, texts[s], flaws, views[s]) for s in SIDES}
                got = {s: wait[s].result() for s in SIDES}
        for s in SIDES:
            plan_ = got[s].get("plan") or (past[s][-1]["plan"] if past[s] else "")
            past[s].append({"when": texts[s].splitlines()[0].lstrip("# "), "told": told(texts[s]), "plan": plan_, "why": got[s].get("why", "")})
        return got

    store = duel.keep(save, sc, cfg)

    def after(battle, replies, why):
        if len(why) > len(done):  # 進め直している間は、先まである記録を短くしない
            store(battle, replies, why)
            dump(save / "tokens.json", dict(spent))
    try:
        if "deploy" in cfg:
            spot = save / "deploy.json"
            if not spot.exists():
                with ThreadPoolExecutor(2) as ex:
                    wait = {s: ex.submit(camp, s) for s in SIDES}
                    dump(spot, {s: wait[s].result() for s in SIDES})
                dump(save / "tokens.json", dict(spent))
            for s, r in load(spot).items():
                sc, _ = place(sc, cfg, s, r["place"])
                past[s].append({"when": "開戦前の布陣", "told": "", "plan": r["plan"], "why": r["why"]})
            store = duel.keep(save, sc, cfg)
        state, _, _ = duel.fight(sc, cfg, seed, cfg["max_turns"], ask, after)
    finally:
        for a in who.values():
            a.p.poll() is None and a.close()
        private = Path(tempfile.gettempdir()) / "trial-logs"
        private.mkdir(parents=True, exist_ok=True)
        dump(private / f"{save.name}-{secrets.token_hex(3)}.json", logs)  # 渡した文のすべて。リポジトリには入れない
    if any(re.search(r"[\w.+-]+@[\w-]+\.\w+", e.get("from", "")) for s in SIDES for e in logs[s]):
        raise RuntimeError("軍師の返答に連絡先らしい文字がある。保存した記録を確かめること")
    return state


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("save"), p.add_argument("--scenario", default="config/scenario_yatsudani_free.json")
    for s in SIDES:
        p.add_argument(f"--{s}", choices=list(load(STYLES)), help="軍師の流儀")
    o = p.parse_args()
    cfg, sc = load_setting(ROOT / "config/balance.json", ROOT / o.scenario)
    for tries in range(1, 6):
        try:
            print("結果", json.dumps(play(sc, cfg, o.save, styles={s: getattr(o, s) for s in SIDES})["result"], ensure_ascii=False))
            break
        except trial.Limit as err:
            sys.exit(f"上限で止まった。同じ命令で続きから始められる: {err}")
        except RuntimeError as err:
            print(f"{tries}回目の失敗。続きから始める:", err, flush=True)
            if "連絡先" in str(err) or tries == 5:
                raise
