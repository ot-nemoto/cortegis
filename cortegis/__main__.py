"""コマンドの入口: python -m cortegis <battle|batch|sensitivity|verify|report|check>"""
import argparse
import json
import sys
from pathlib import Path

from . import batch, live, report, strategists
from .board import SIDES
from .record import dump, load, load_battle, load_setting, save_battle
from .runner import replay, run_battle

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None):
    p = argparse.ArgumentParser(prog="cortegis", description="合戦シミュレーション")
    p.add_argument("--config", default=ROOT / "config/balance.json")
    p.add_argument("--scenario", default=ROOT / "config/scenario_seorigahara.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("battle", help="1合戦を最後まで動かして記録する")
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--out", help="保存先（省略時は battles/seed-<種>）")
    for s in SIDES:
        a.add_argument(f"--{s}", choices=list(strategists.REGISTRY), help="軍師の種類")
    for name, text, n in (("batch", "種を変えて多数の合戦を集計する", 100), ("sensitivity", "何が勝敗を決めるかを調べる", 200)):
        a = sub.add_parser(name, help=text)
        a.add_argument("--count", type=int, default=n)
        a.add_argument("--first", type=int, default=1)
        a.add_argument("--jobs", type=int)
        a.add_argument("--out", help="保存先フォルダー（省略時は画面に出すだけ）")
    for name, text in (("verify", "記録を同じ種で再現し、一致を確かめる"), ("report", "narration.md と記録から report.md を作る"), ("check", "報告と記録の食い違いを調べる")):
        a = sub.add_parser(name, help=text)
        a.add_argument("folder")
    a = sub.add_parser("start", help="実際の時刻に合わせて1時間に1ターン進む合戦を用意する")
    a.add_argument("folder")
    a.add_argument("--at", help="開戦の日時。例 2027-01-01T06:00+09:00（省略時は次の朝6時、日本時間）")
    a.add_argument("--seed", type=int, help="省略時は無作為")
    a = sub.add_parser("tick", help="今の時刻までの分だけ合戦を進める。遅れていれば追いつく")
    a.add_argument("folder")
    a.add_argument("--now", help="今の日時の代わりに使う日時（試し用）")
    o = p.parse_args(argv)
    cfg, sc = load_setting(o.config, o.scenario)
    if o.cmd == "battle":
        names = {s: getattr(o, s) or sc["armies"][s]["strategist"] for s in SIDES}
        b = run_battle(sc, cfg, o.seed, names)
        out = Path(o.out) if o.out else ROOT / "battles" / f"seed-{o.seed}"
        save_battle(out, b, sc, cfg)
        print(f"全{b['final']['turn']}ターン。{b['final']['result']['text']}\n記録: {out}\n抜き書き: {out / 'digest.md'}")
    elif o.cmd == "batch":
        seeds = range(o.first, o.first + o.count)
        rows = batch.run_many([(sc, cfg, s) for s in seeds], o.jobs)
        s = batch.summarize(rows, sc)
        text = batch.markdown(s, sc, seeds)
        if o.out:
            Path(o.out).mkdir(parents=True, exist_ok=True)
            dump(Path(o.out) / "summary.json", {"summary": s, "battles": rows})
            (Path(o.out) / "summary.md").write_text(text, encoding="utf-8")
        print(text)
    elif o.cmd == "sensitivity":
        res = batch.sensitivity(sc, cfg, list(range(o.first, o.first + o.count)), o.jobs)
        lines = ["# 何が勝敗を決めるか", "", f"片方の軍だけ条件を変えたときの、その軍の勝率（引き分けは勝ちに数えない）。各{o.count}合戦を東西で2回。", "",
                 "| 変えた条件 | 白嶺軍を変えた場合 | 朱浜軍を変えた場合 | 平均 |", "|---|---|---|---|"]
        lines += [f"| {k} | {v['west']:.1%} | {v['east']:.1%} | {v['average']:.1%} |" for k, v in res.items()]
        text = "\n".join(lines) + "\n"
        if o.out:
            Path(o.out).mkdir(parents=True, exist_ok=True)
            (Path(o.out) / "sensitivity.md").write_text(text, encoding="utf-8")
        print(text)
    elif o.cmd == "verify":
        old = load_battle(o.folder)
        given = Path(o.folder) / "replies.json"
        new = replay(old["scenario"], old["config"], old["seed"], load(given)) if given.exists() else \
            run_battle(old["scenario"], old["config"], old["seed"], old["strategists"], old["turns"])
        new = json.loads(json.dumps(new))
        same = new["records"] == old["records"] and new["final"] == old["final"]
        print("一致: 同じ種で全ターンが再現できた" if same else "不一致: 記録を再現できない")
        return 0 if same else 1
    elif o.cmd == "start":
        b = live.start(o.folder, sc, cfg, o.at, o.seed)
        print(f"用意した: {o.folder}（開戦 {b['live']['start']}）")
    elif o.cmd == "tick":
        n, b = live.tick(o.folder, o.now)
        end = b["final"]["result"]
        print(f"{n}ターン進めた。今は{b['final']['turn']}ターン目。" + (end["text"] if end else "合戦は続いている"))
    elif o.cmd == "report":
        print(f"作成: {report.build(o.folder)}")
    elif o.cmd == "check":
        bad = report.check(o.folder)
        print("\n".join(bad) or "食い違いは見つからなかった")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
