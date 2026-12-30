"""戦の記録からノウハウを書かせる: python3 tools/learn.py <新しい版.md> <記録フォルダー>... [--old <前の版.md>]

書き手も隔離した `claude -p`。渡すのは軍師用の説明書と、戦の記録（両軍の読みと出来事）と、前の版だけ。
試験用の戦場（広野）の記録は、渡そうとすると止まる。
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import duel  # noqa: E402
from cortegis.board import SIDES  # noqa: E402
from cortegis.engine import ACTION_NAME  # noqa: E402
from cortegis.record import load, load_battle  # noqa: E402
from trial import Agent, read  # noqa: E402

KEEP = {"trap_sprung", "trap_spotted", "ambush", "night_raid", "provoked", "provoke_failed", "decoy_fooled", "decoy_exposed", "fire", "fire_failed", "burned", "rout",
        "destroyed", "rally", "pincer", "isolated", "trapped", "hq_breach", "defiance", "landmark", "duel", "trap_set", "decoy_set"}
LIMIT = 2600
ROLE = "あなたは合戦の記録から教訓を引き出す軍学者。渡された説明書と記録だけをもとに書く。返事はJSONを一つだけ。"
TASK = f"""
# 頼み

上の記録を読み、次に別の戦場で別の軍を率いる軍師に渡す「ノウハウ」を書く。

- 両軍の「読み」と、実際に起きたことの食い違いに注目する。うまくいった手と、同じ失敗のくり返しの両方から学ぶ。
- 前の版を持って戦った記録があれば、その教えが勝ちにつながったか、かえって足を引いたかを確かめる。
- 戦の長さは一日余りから数日まで、いろいろある。長さや勝ち方によって使い分ける教えは、その条件を書く。
- **どの戦場でも使える形で書く。** 地名、座標、将の名前、軍の名前、ターン番号は本文に書かない。
- 説明書にすでに書いてある決まりをくり返さない。決まりをどう使うか、いつ使わないかを書く。
- 「いつ」「何をする」「なぜ」が分かる、すぐ動ける文にする。心構えだけの文は書かない。
- 記録から言えることだけを書く。一度しか見ていないことは「一度だけ」と断る。
- 見せ旗を士気の数字で見破る方法は、道具の不具合なので書かない。
- 全体で{LIMIT}字以内。見出しと箇条書きのMarkdown。

返す形:
{{"knowhow": "ノウハウの本文（Markdown）", "evidence": [{{"lesson": "教訓の短い名前", "from": "根拠になった場面。時刻と隊の名前を入れる"}}], "changed": "前の版から変えた所と理由。前の版がなければ空"}}
"""


def chronicle(folder):
    """両軍の読みと、時刻ごとの出来事と損害だけの短い記録。"""
    b, why = load_battle(folder), {c["turn"]: c for c in load(Path(folder) / "councils.json")}
    names = {i: u["name"] for i, u in b["initial"]["units"].items()}
    army = {s: b["scenario"]["armies"][s]["name"] for s in SIDES}
    out = [f"# 記録: {b['scenario']['name']}（{b['scenario']['description']}）", ""]
    done = Path(folder) / "done.json"
    if done.exists():  # 腕試しの記録。どちらが前の版を持っていたかを添える
        plan, side = load(Path(folder).parent / "plan.json"), load(done)["side"]
        out += ["、".join(f"{army[s]}の軍師のノウハウ: {plan[side[s]]}" for s in SIDES), ""]
    for r in b["records"]:
        c = why.get(r["turn"])
        if c:
            for s in SIDES:
                acts = "、".join(f"{names.get(o.get('unit'), '?')}={ACTION_NAME.get(o.get('action'), o.get('action'))}" for o in c[s]["orders"] if isinstance(o, dict))
                out.append(f"- [{r['turn']}] {army[s]}の作戦「{c[s]['plan']}」読み「{c[s]['why']}」 {acts}")
        ev = [e["text"] for e in r["events"] if e["type"] in KEEP]
        lost = [f"{names[i]}{a['lost']}" for i, a in r["after"].items() if a.get("lost")]
        if ev or lost:
            out.append(f"- [{r['turn']}] {r['day']}日目{r['hour']}時: " + " / ".join(ev) + (f"　損害 {'、'.join(lost)}" if lost else ""))
    out += ["", "決着: " + b["result"]["text"], "残る兵と接近度: " + "、".join(f"{army[s]} 兵{b['score'][s]['troops']:.0%} 接近{b['score'][s]['approach']:.0%}" for s in SIDES)]
    return "\n".join(out), b


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path), p.add_argument("folders", nargs="+"), p.add_argument("--old", type=Path)
    o = p.parse_args()
    if o.out.exists():
        raise SystemExit(f"{o.out} はもうある。版は書き換えずに足していく")
    books = [chronicle(f) for f in o.folders]
    if any(b["scenario"]["id"] == "trial_hirono" for _, b in books):
        raise SystemExit("広野は試験用の戦場なので、ノウハウ作りには使わない")
    first = books[0][1]
    text = duel.brief(first["scenario"], first["config"], "west").split("## 自軍の部隊")[0]
    text = "# 軍師用の説明書（参考）\n\n" + text + "\n\n" + "\n\n".join(t for t, _ in books)
    if o.old:
        text += "\n\n# 前の版のノウハウ\n\n" + o.old.read_text("utf-8") + "\n\n前の版を直す形で書く。外れた教訓は消し、足りないものを足す。"
    a = Agent([], ROLE)
    r = read(a.say(text + "\n" + TASK))
    names = {u["name"] for _, b in books for u in b["initial"]["units"].values()} | {m["name"] for _, b in books for m in b["scenario"]["landmarks"]}
    for _ in range(2):
        body = (r or {}).get("knowhow", "")
        bad = [n for n in sorted(names | {n[:2] for n in names if len(n) >= 4}) if n in body] + ([f"{len(body)}字ある（{LIMIT}字まで）"] if len(body) > LIMIT else []) + ([] if body else ["形が読めない"])
        if not bad:
            break
        r = read(a.say("次の点を直して、JSONの全体をもう一度返すこと: " + "、".join(bad)))
    a.close()
    o.out.parent.mkdir(parents=True, exist_ok=True)
    o.out.write_text(r["knowhow"].strip() + "\n", "utf-8")
    src = "、".join(f"`{Path(f)}`" for f in o.folders)
    o.out.with_suffix(".source.md").write_text(f"# {o.out.stem} の根拠\n\n元にした記録: {src}" + (f"（前の版: {o.old.stem}）" if o.old else "") + "。このファイルは軍師に渡さない。\n\n"
                                               + "\n".join(f"- **{e['lesson']}**: {e['from']}" for e in r["evidence"]) + (f"\n\n## 前の版からの変更\n\n{r['changed']}" if r.get("changed") else "") + "\n", "utf-8")
    print(len(r["knowhow"]), "字。残った指摘:", bad)


if __name__ == "__main__":
    main()
