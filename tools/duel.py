"""両軍の軍師をエージェント（別々に動くAI）に任せて戦わせる。

  python3 tools/duel.py host <対戦フォルダー> --until 150 --save battles/<名前>   進行役。両軍の命令がそろうと時を進める
  python3 tools/duel.py <軍のフォルダー> wait                              軍師: 次の盤面が届くまで待って読む
  python3 tools/duel.py <軍のフォルダー> send <命令.json>                  軍師: 命令を出し、次の盤面を待つ
  python3 tools/duel.py <軍のフォルダー> look <x> <y> [半径]               軍師: 地形と標高を見る
  python3 tools/duel.py <軍のフォルダー> route <部隊ID> <x> <y>            軍師: 行軍の見込み時間

軍のフォルダーには、その軍から見えるものだけを置く。盤面の全体と乱数の種は進行役だけが持つ。
"""
import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cortegis.board import SIDES, Board, dist  # noqa: E402
from cortegis.engine import ACTION_NAME, STATE_NAME, new_battle, step  # noqa: E402
from cortegis.orders import validate  # noqa: E402
from cortegis.record import dump, load, load_setting, save_battle  # noqa: E402
from cortegis.view import _told, build_view  # noqa: E402

# 自軍にこれが起きたら、予定の時間を待たずに軍師へ知らせる
ALARM = {"sighted", "first_clash", "ambush", "trap_sprung", "night_raid", "provoked", "decoy_exposed", "fire", "burned", "rout", "destroyed", "hq_breach"}
ONCE = {"provoke", "fire"}  # 一度だけ行う命令
MAX_HOURS = 8


def put(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ---- 進行役 ----
def standing(view, board, order, fresh):
    """前に出した命令を、今の盤面で続けられる形に直す。終わった命令は then（既定は守備）に移る。"""
    o = {k: order[k] for k in ("unit", "action", "target", "aim") if order.get(k) is not None}
    me = next(u for u in view["units"] if u["id"] == o["unit"])
    act, target, done = o.get("action"), o.get("target"), False
    if not fresh:
        if act in ONCE:
            done = True
        elif act in ("move", "retreat"):
            done = me["pos"] == (target or view["my_hq"])
        elif act == "decoy":
            done = me["decoys_made"] > order["count"]
        elif act == "trap":
            done = view["traps_made"][me["id"]] > order["count"]
        elif act == "attack" and not any(u["id"] == target and not u["mine"] for u in view["units"]):
            last = view["last_seen"].get(target)
            if last and me["pos"] != last["pos"]:
                return {**o, "action": "move", "target": last["pos"]}  # 見失った敵は、最後に見た場所まで追う
            done = True
        elif act == "support" and not any(u["id"] == target for u in view["units"]):
            done = True
    if done:
        act = order.get("then") if order.get("then") in ("ambush", "defend", "trap", "decoy", "wait") else "defend"
        order.update(action=act, target=None, count=view["traps_made"][me["id"]] if act == "trap" else me["decoys_made"], then=None)
        o = {"unit": o["unit"], "action": act, "aim": o.get("aim", "")}
    if o["action"] == "ambush" and not board.tdata(me["pos"]).get("conceal"):
        o["action"] = "defend"
    return o


def host(folder, scenario, until, save):
    cfg, sc = load_setting(ROOT / "config/balance.json", scenario)
    state = new_battle(sc, cfg, secrets.randbelow(10**6))
    initial = json.loads(json.dumps(state))
    records, replies, why, held = [], [], [], {s: {} for s in SIDES}
    plans, since, k = {s: "" for s in SIDES}, 0, 0
    for s in SIDES:
        (folder / s).mkdir(parents=True, exist_ok=True)
        dump(folder / s / "land.json", {"map": sc["map"], "height": sc["height"], "legend": sc["legend"], "landmarks": sc["landmarks"],
                                        "armies": {x: {"name": sc["armies"][x]["name"], "hq": sc["armies"][x]["hq"]} for x in SIDES}, "cfg": cfg})
        put(folder / s / "brief.md", brief(sc, cfg, s))

    def finish():
        b = {"initial": initial, "final": state, "records": records, "strategists": {s: "agent" for s in SIDES}}
        save_battle(save, b, sc, cfg)
        dump(Path(save) / "replies.json", replies)
        dump(Path(save) / "councils.json", why)

    while state["result"] is None and state["turn"] < until:
        k += 1
        views = {s: build_view(state, sc, cfg, s, records) for s in SIDES}
        for s in SIDES:
            land = {"turn": state["turn"] + 1, "units": [{x: u[x] for x in ("id", "arm", "pos")} for u in views[s]["units"] if u["mine"]]}
            put(folder / s / "now.json", json.dumps(land))
            put(folder / s / f"view_{k:03}.txt", tell(views[s], sc, cfg, s, records[since:], held[s], k))
        got = {}
        while len(got) < 2:
            for s in SIDES:
                f = folder / s / f"send_{k:03}.json"
                if s in got or not f.exists():
                    continue
                try:
                    r = json.loads(f.read_text(encoding="utf-8"))
                    assert isinstance(r, dict) and isinstance(r.get("orders", []), list)
                    bad = check(state, sc, cfg, s, r, held[s], views[s])
                except (ValueError, AssertionError, AttributeError, TypeError, KeyError) as err:
                    bad = [f"命令書の形式が読めない: {err}"]
                if bad and not (folder / s / f"bad_{k:03}.txt").exists():  # 書き直しは一度だけ
                    f.unlink()
                    put(folder / s / f"bad_{k:03}.txt", "\n".join(bad))
                    continue
                got[s] = r if not (bad and "形式" in bad[0]) else {}
            time.sleep(0.3)
        for s in SIDES:
            plans[s] = str(got[s].get("plan") or plans[s])
            mine = {u["id"]: u for u in views[s]["units"] if u["can_order"]}
            for o in got[s].get("orders", []):
                if isinstance(o, dict) and o.get("unit") in mine:
                    u = o["unit"]
                    held[s][u] = {**o, "fresh": True, "count": views[s]["traps_made"][u] if o.get("action") == "trap" else mine[u]["decoys_made"]}
        hours = [r.get("hours") if type(r.get("hours")) is int else 3 for r in got.values()]
        why.append({"turn": state["turn"] + 1, **{s: {"plan": plans[s], "why": str(got[s].get("why", "")), "hours": got[s].get("hours"), "orders": got[s].get("orders", [])} for s in SIDES}})
        since = len(records)
        for _ in range(max(1, min(MAX_HOURS, *hours))):
            reply, board = {}, Board(sc, cfg).set_turn(state["turn"] + 1).load(state)
            for s in SIDES:
                v = build_view(state, sc, cfg, s, records)
                orders = []
                for u in v["units"]:
                    if u["can_order"]:
                        o = held[s].setdefault(u["id"], {"unit": u["id"], "action": "defend", "aim": "", "count": 0})
                        orders.append(standing(v, board, o, o.pop("fresh", False)))
                reply[s] = {"plan": plans[s], "orders": orders}
            state, rec = step(state, reply, sc, cfg)
            records.append(rec)
            replies.append(reply)
            if state["result"] or state["turn"] >= until or any(
                    e["type"] in ALARM and _told(e, s, {i for i, u in state["units"].items() if u["side"] == s}, True) for e in rec["events"] for s in SIDES):
                break
        finish()
        print(k, state["turn"], [e["text"] for e in rec["events"] if e["type"] in ALARM][:4], flush=True)
    text = (state["result"] or {"text": "予定の時刻になったので、ここで打ち切る"})["text"]
    for s in SIDES:
        put(folder / s / f"view_{k + 1:03}.txt", tell(build_view(state, sc, cfg, s, records), sc, cfg, s, records[since:], held[s], k + 1) + f"\n\n【終わり】{text}\n")
    print("終わり", text, flush=True)


def check(state, sc, cfg, side, reply, held, view):
    """この軍が知りうることだけで分かる、命令の不備。"""
    _, _, _, bad = validate({**json.loads(json.dumps(state)), "turn": state["turn"] + 1}, Board(sc, cfg), side, {"orders": reply.get("orders", [])})
    out = [f"{b['unit'] or '?'}: {b['reason']} {b['raw']}" for b in bad if b["reason"] != "命令がない"]
    if not held:
        given = {o.get("unit") for o in reply.get("orders", []) if isinstance(o, dict)}
        out += [f"{u['id']}: 最初の命令がない" for u in view["units"] if u["can_order"] and u["id"] not in given]
    return out


def tell(v, sc, cfg, side, records, held, k):
    board = Board(sc, cfg)
    board.burnt = {tuple(p) for p in v["burnt"]}
    name = {u["id"]: u["name"] for a in sc["armies"].values() for u in a["units"]}
    where = lambda p: f"({p[0]},{p[1]}){board.place(p)}" + (f"・標高{board.height(p)}" if board.height(p) else "")
    arm = {a: c["name"] for a, c in cfg["arms"].items()}
    out = [f"# 盤面 {k}　{v['day']}日目 {v['hour']}時{'（夜）' if v['night'] else ''}　第{v['turn']}ターン（全{v['max_turns']}）", ""]
    mine = {u["id"] for u in v["units"] if u["mine"]} | {u["id"] for u in sc["armies"][side]["units"]}
    if records:
        out.append("## 前の命令のあとに起きたこと")
        for r in records:
            ev = [e["text"] for e in r["events"] if _told(e, side, mine, True)]
            lost = [f"{name[i]}-{a['lost']}" for i, a in r["after"].items() if i in mine and a.get("lost")]
            if ev or lost:
                out.append(f"- {r['day']}日目{r['hour']}時: " + " / ".join(ev) + (f"　自軍の損害 {'、'.join(lost)}" if lost else ""))
        if len(out) == 3:
            out.append("- 変わったことはなかった")
        out.append("")
    out.append("## 自軍（ID 名 兵種 | 位置 | 兵 士気 疲れ | 今の命令）")
    for u in v["units"]:
        if u["mine"]:
            o = held.get(u["id"], {})
            now = f"{ACTION_NAME.get(o.get('action'), '')}{' ' + str(o['target']) if o.get('target') else ''}" if o else "まだない"
            st = "" if u["state"] == "normal" else f" 【{STATE_NAME[u['state']]}】"
            st += f" 【激怒: {name[u['provoked_by']]}を追う】" if u["provoked_by"] else ""
            out.append(f"- {u['id']} {u['name']} {arm[u['arm']]} | {where(u['pos'])} | {u['troops']} 士気{u['morale']:.0f} 疲れ{u['fatigue']:.0f}{st} | {now}")
    gone = [i for i in mine if not any(u["id"] == i for u in v["units"])]
    if gone:
        out.append("- 潰滅: " + "、".join(name[i] for i in sorted(gone)))
    out += ["", "## 見えている敵"]
    for u in v["units"]:
        if not u["mine"]:
            near = sorted((dist(u["pos"], m["pos"]), m["name"]) for m in v["units"] if m["mine"])[:2]
            out.append(f"- {u['id']} {u['name']} {arm[u['arm']]} | {where(u['pos'])} | 兵{u['troops']} 士気{u['morale']:.0f} {STATE_NAME[u['state']]} | 近い味方 " + "、".join(f"{n}まで{d}" for d, n in near))
    if out[-1].startswith("##"):
        out.append("- なし")
    if v["last_seen"]:
        out += ["", "## 見失った敵（最後に見た所）"] + [f"- {i} {name[i]} | {where(q['pos'])} | 兵{q['troops']} | {v['turn'] - 1 - q['turn']}時間前" for i, q in v["last_seen"].items()]
    for s, text in ((side, "敵本陣に居座って"), ("east" if side == "west" else "west", "自軍の本陣に居座られて")):
        if v["hq_hold"][s]:
            out += ["", f"【本陣】{text}{v['hq_hold'][s]}ターン。あと{cfg['hq_hold_turns'] - v['hq_hold'][s]}ターンで決着"]
    traps = [f"({t['pos'][0]},{t['pos'][1]})" for t in v["my_traps"]]
    out += ["", f"罠: {'、'.join(traps) or 'なし'}　見せ旗: {'、'.join(name[d['by']] + str(tuple(d['pos'])) for d in v['my_decoys']) or 'なし'}　燃えている森: {[tuple(f['pos']) for f in v['fires']] or 'なし'}"]
    return "\n".join(out)


def brief(sc, cfg, side):
    a, f = sc["armies"][side], cfg["field"]
    p, arms = f["plots"], cfg["arms"]
    flip = (f"敵の本陣は{tuple(sc['armies'][[s for s in SIDES if s != side][0]]['hq'])}")
    units = "\n".join(f"- {u['id']} {u['name']}（{arms[u['arm']]['name']}、{cfg['traits'][u['trait']]['name']}）武勇{u['valor']} 統率{u['command']} 知略{u['wit']}　開始{tuple(u['pos'])}　{u['persona']}　技「{u['skill']['name']}」{u['skill']['text']}" for u in a["units"])
    rows = "\n".join(f"{y:2} {r}" for y, r in enumerate(sc["map"]))
    high = "\n".join(f"{y:2} {r}" for y, r in enumerate(sc["height"]))
    return f"""# {a['name']}の軍師へ

八谷の戦い。{a['name']}10隊と敵10隊（1隊1000人）が戦う。本陣は{tuple(a['hq'])}、{flip}。地図は61×37マス、1マス約1km、1ターン1時間。開戦は1日目の朝6時、最大150ターン。地形は180度の点対称で、条件は対等。
**見えるのは自軍の部隊から見える敵だけ。** 敵の編成も位置も、見えるまで分からない。

## 勝ち方
- 敵本陣のマスに{cfg['hq_hold_turns']}ターン居座る。または、戦える敵を{cfg['army_break']}隊以下にする。
- 時間切れなら、残る兵の割合（6割）と敵本陣への近さ（4割）で判定。

## 動き
- 1時間の行軍力は槍{arms["spear"]["move"]}・弓{arms["bow"]["move"]}・騎馬{arms["cavalry"]["move"]}。距離は縦横のマス数の合計で数える。入るのに要る力: 街道1、橋1、平地2、村2、森4（騎馬6）、浅瀬4、川9、険しい山9。登りは標高1ごとに+1。足りない分は次の時間に持ち越して越える。
- 味方のいるマスには入れない。敵に隣り合うと足が止まる。`route` は敵や味方を避けない見込み。

## 戦い
- 槍は騎馬に強く（1.3倍）、騎馬は弓に強く（1.35倍）、弓は槍に強い（1.25倍）。弓は2マス先まで射てる（標高{f['hill_height']}以上なら3マス）。離れて射れば反撃されない。
- 挟み撃ち、高い側からの攻撃は強い。守備は受ける損害を減らす。森は守りに強く、川や浅瀬の中は弱い。橋や浅瀬の出口を押さえると有利。
- 兵の割合が大きく減るか士気が10以下で壊走する。味方と離れて孤立すると士気が下がる。疲れると攻撃が最大4割弱まる。敵と離れて守備・待機・伏兵で休むと疲れがとれ、本陣や村の近くでは失った兵の一部が戻る。

## 目と夜
- 昼は6マス先まで見える（標高1ごとに+1）。森・険しい山の部隊は3マス、村は4マス、伏兵中は1マスまで近づかないと見えない。尾根の向こうは見えない。
- 夜は19時から翌4時台まで。3マスしか見えず、攻撃は弱く、行軍は疲れる。戦っていない敵へ忍び寄って攻めると夜襲（1.6倍）。

## 命令
| action | target | 内容 |
|---|---|---|
| attack | 敵のID | 見えている敵を攻める。見失えば最後に見た所まで追う |
| move | [x,y] | 進む。行く手に敵がいれば戦う |
| defend | なし | その場で守る |
| support | 味方のID | 付き従い、助ける |
| retreat | [x,y]（省略時は本陣） | 戦いを避けて退く |
| wait | なし | 休む |
| ambush | なし | 森・村・険しい山で伏せる。敵が{f['ambush_spring']}マス以内に来ると襲い、最初の一撃は{f['ambush_attack']}倍 |
| trap | なし | 今いるマスに{f['trap_turns']}時間かけて罠を張る（1隊{f['traps_per_unit']}つまで）。敵が罠から{f['trap_radius']}マス以内に入ると兵の8%を失い足が止まる |
| provoke | 敵のID | {p['provoke']['range']}マス以内の敵将を怒らせ、{p['provoke']['turns']}時間、自分を追わせる。知略で上回り、相手が猛進・功名の将なら効きやすい。次まで{p['provoke']['cool']}時間あく |
| decoy | なし | {p['decoy']['turns']}時間かけて今いるマスに見せ旗を立てる。敵には自分の隊に見える。敵が{p['decoy']['expose']}マス以内に来るか、本物の姿を見られるとばれる（1隊{p['decoy']['limit']}回） |
| fire | [x,y] | 隣（弓は2マス先まで）の森に火を放つ。知略が高いほど成功しやすい。{p['fire']['burn']}時間燃え、隣の森へ広がることがある。中の隊は敵味方とも毎時9%の兵と士気を失う（1隊{p['fire']['limit']}回） |

将は性格によって、まれに命令に背く。壊走中の隊には命令できない（自分で立て直すのを待つ）。罠と見せ旗は、本陣・橋・浅瀬・川には置けない。

## 命令書（JSON）
```json
{{"plan": "今の作戦を一文で（120字以内）", "why": "何を読み、なぜそうするか（200字以内）", "hours": 6,
 "orders": [{{"unit": "ID", "action": "move", "target": [20, 18], "then": "ambush", "aim": "この隊の狙い（40字以内）"}}]}}
```
- 書かなかった隊は前の命令を続ける。**最初の命令書には全10隊を書く。**
- `then` は着いたあと、仕掛け終えたあとの行動（ambush / defend / trap / decoy / wait、省略時は defend）。
- `hours` は次に命令を出すまでの時間（1〜{MAX_HOURS}）。両軍の短いほうが使われ、大きな動きがあれば予定より早く止まる。

## 自軍の部隊
{units}

## 地名
{'、'.join(f"{m['name']}({m['pos'][0]},{m['pos'][1]})" for m in sc['landmarks'])}

## 地図（左端は y、x は左から0。. 平地　= 街道　F 森　M 険しい山　R 川　D 浅瀬　B 橋　V 村　W 白嶺軍本陣　E 朱浜軍本陣）
```
{rows}
```

## 標高（0〜5）
```
{high}
```
"""


# ---- 軍師 ----
def wait(home, k, bad=False):
    end = time.time() + 540
    while time.time() < end:
        if bad and (home / f"bad_{k - 1:03}.txt").exists() and not (home / f"send_{k - 1:03}.json").exists():
            return "命令書に不備がある。直して send し直すこと（次は不備のある隊だけ待機になる）\n" + (home / f"bad_{k - 1:03}.txt").read_text(encoding="utf-8")
        f = home / f"view_{k:03}.txt"
        if f.exists():
            return f.read_text(encoding="utf-8")
        time.sleep(0.4)
    return "まだ時が進んでいない。wait をもう一度実行すること"


def latest(home):
    return max((int(p.stem[5:]) for p in home.glob("view_*.txt")), default=0)


def main():
    if sys.argv[1] == "host":
        p = argparse.ArgumentParser()
        p.add_argument("cmd"), p.add_argument("folder", type=Path)
        p.add_argument("--scenario", default=ROOT / "config/scenario_yatsudani.json")
        p.add_argument("--until", type=int, default=150), p.add_argument("--save", required=True)
        o = p.parse_args()
        return host(o.folder, o.scenario, o.until, o.save)
    home, cmd, rest = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    k = latest(home)
    if cmd == "wait":
        sent = (home / f"send_{k:03}.json").exists()
        print(wait(home, max(1, k + sent), sent))
    elif cmd == "send":
        data = Path(rest[0]).read_text(encoding="utf-8")
        json.loads(data)
        if (home / f"send_{k:03}.json").exists():
            return print("この盤面の命令書はもう出した。wait で待つこと")
        put(home / f"send_{k:03}.json", data)
        time.sleep(1)
        print(wait(home, k + 1, True))
    else:
        land = load(home / "land.json")
        board = Board(land, land["cfg"])
        if cmd == "look":
            x, y, r = int(rest[0]), int(rest[1]), int(rest[2]) if len(rest) > 2 else 5
            xs = range(max(0, x - r), min(board.w, x + r + 1))
            print("各マスは 地形と標高。列 x =", *xs)
            for j in range(max(0, y - r), min(board.h, y + r + 1)):
                print(f"y={j:2}", " ".join(land["map"][j][i] + land["height"][j][i] for i in xs))
        elif cmd == "route":
            me = next(u for u in load(home / "now.json")["units"] if u["id"] == rest[0])
            at, goal, need, path = tuple(me["pos"]), (int(rest[1]), int(rest[2])), 0, []
            while at != goal and len(path) < 200:
                nxt = board.next_step(at, goal, set(), set(), "east" == home.name, me["arm"])
                need += board.enter_cost(at, nxt, me["arm"])
                at = nxt
                path.append(at)
            print(f"約{-(-need // land['cfg']['arms'][me['arm']]['move'])}時間。道筋:", *path[::3], goal)


if __name__ == "__main__":
    main()
