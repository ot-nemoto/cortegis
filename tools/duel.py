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
from cortegis.spec import rules, skill  # noqa: E402
from cortegis.view import _told, build_view  # noqa: E402

# 自軍にこれが起きたら、予定の時間を待たずに軍師へ知らせる
ALARM = {"sighted", "first_clash", "ambush", "trap_sprung", "night_raid", "provoked", "decoy_exposed", "fire", "burned", "rout", "destroyed", "hq_breach"}
ONCE = {"provoke", "fire"}  # 一度だけ行う命令
MAX_HOURS = 8


def pause(cfg, passed, kinds):
    """予定の時間より早く軍議を開くか。council の決まりがあれば、前の命令から respite 時間は、急ぎの知らせでだけ止まる。"""
    c = cfg.get("council")
    if not c:
        return bool(kinds & ALARM)
    return bool(kinds & set(c["urgent"])) or passed >= c["respite"] and bool(kinds & (ALARM | {"crumbling"}))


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
        elif act == "shoot" and not any(u["id"] == target and not u["mine"] for u in view["units"]):
            done = True
        elif act == "attack" and not any(u["id"] == target and not u["mine"] for u in view["units"]):
            last = view["last_seen"].get(target)
            if last and me["pos"] != last["pos"]:
                return {**o, "action": "move", "target": last["pos"]}  # 見失った敵は、最後に見た場所まで追う
            done = True
        elif act == "support" and not any(u["id"] == target for u in view["units"]):
            done = True
    if done:
        act = order.get("then") if order.get("then") in ("ambush", "hide", "defend", "trap", "decoy", "wait") else "defend"
        order.update(action=act, target=None, count=view["traps_made"][me["id"]] if act == "trap" else me["decoys_made"], then=None)
        o = {"unit": o["unit"], "action": act, "aim": o.get("aim", "")}
    if o["action"] in ("ambush", "hide") and not board.tdata(me["pos"]).get("conceal"):
        o["action"] = "defend"
    return o


def fight(sc, cfg, seed, until, ask, done, names=None):
    """合戦を最後まで進める。ask(k, 盤面の文, 確かめる関数, views) が両軍の命令書を返す。done(合戦, 命令, 評定) は区切りごとに呼ぶ。"""
    state = new_battle(sc, cfg, seed)
    initial = json.loads(json.dumps(state))
    records, replies, why, held = [], [], [], {s: {} for s in SIDES}
    plans, since, k = {s: "" for s in SIDES}, 0, 0
    while state["result"] is None and state["turn"] < until:
        k += 1
        views = {s: build_view(state, sc, cfg, s, records) for s in SIDES}
        texts = {s: tell(views[s], sc, cfg, s, records[since:], held[s], k) for s in SIDES}

        def flaws(s, r):
            """命令書の不備。形式から読めなければ None ではなく「形式」で始まる文が一つだけ返る。"""
            try:
                assert isinstance(r, dict) and isinstance(r.get("orders", []), list)
                return check(state, sc, cfg, s, r, held[s], views[s])
            except (AssertionError, AttributeError, TypeError, KeyError) as err:
                return [f"命令書の形式が読めない: {err}"]
        got = ask(k, texts, flaws, views)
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
        for passed in range(1, max(cfg.get("council", {}).get("respite", 1), min(MAX_HOURS, *hours)) + 1):  # 決まりがあれば、下限より短くは刻めない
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
            heard = {e["type"] for e in rec["events"] for s in SIDES if _told(e, s, {i for i, u in state["units"].items() if u["side"] == s}, True)}
            if state["result"] or state["turn"] >= until or pause(cfg, passed, heard):
                break
        done({"initial": initial, "final": state, "records": records, "strategists": names or {s: "agent" for s in SIDES}}, replies, why)
        print(k, state["turn"], [e["text"] for e in rec["events"] if e["type"] in ALARM][:4], flush=True)
    text = (state["result"] or {"text": "予定の時刻になったので、ここで打ち切る"})["text"]
    print("終わり", text, flush=True)
    return state, {s: tell(build_view(state, sc, cfg, s, records), sc, cfg, s, records[since:], held[s], k + 1) + f"\n\n【終わり】{text}\n" for s in SIDES}, k + 1


def keep(save, sc, cfg):
    def done(battle, replies, why):
        save_battle(save, battle, sc, cfg)
        dump(Path(save) / "replies.json", replies)
        dump(Path(save) / "councils.json", why)
    return done


def host(folder, scenario, until, save):
    """軍ごとのフォルダーに盤面を置き、命令書が置かれるのを待つ。"""
    cfg, sc = load_setting(ROOT / "config/balance.json", scenario)
    for s in SIDES:
        (folder / s).mkdir(parents=True, exist_ok=True)
        dump(folder / s / "land.json", {"map": sc["map"], "height": sc["height"], "legend": sc["legend"], "landmarks": sc["landmarks"],
                                        "armies": {x: {"name": sc["armies"][x]["name"], "hq": sc["armies"][x]["hq"]} for x in SIDES}, "cfg": cfg})
        put(folder / s / "brief.md", brief(sc, cfg, s))

    def ask(k, texts, flaws, views):
        for s in SIDES:
            put(folder / s / "now.json", json.dumps(now(views[s])))
            put(folder / s / f"view_{k:03}.txt", texts[s])
        got = {}
        while len(got) < 2:
            for s in SIDES:
                f = folder / s / f"send_{k:03}.json"
                if s in got or not f.exists():
                    continue
                try:
                    r = json.loads(f.read_text(encoding="utf-8"))
                    bad = flaws(s, r)
                except ValueError as err:
                    bad = [f"命令書の形式が読めない: {err}"]
                if bad and not (folder / s / f"bad_{k:03}.txt").exists():  # 書き直しは一度だけ
                    f.unlink()
                    put(folder / s / f"bad_{k:03}.txt", "\n".join(bad))
                    continue
                got[s] = r if not (bad and "形式" in bad[0]) else {}
            time.sleep(0.3)
        return got
    _, last, k = fight(sc, cfg, secrets.randbelow(10**6), until, ask, keep(save, sc, cfg))
    for s in SIDES:
        put(folder / s / f"view_{k:03}.txt", last[s])


def now(view):
    """道のりの見積もりに使う、この軍に見えている今の盤面。"""
    return {"turn": view["turn"], "units": [{x: u[x] for x in ("id", "arm", "pos")} for u in view["units"] if u["mine"]],
            "foes": [u["pos"] for u in view["units"] if not u["mine"]], "burnt": view["burnt"], "fires": [f["pos"] for f in view["fires"]]}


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
            lost = [f"{name[i]}-{r['before'][i]['troops'] - a['troops']}" for i, a in r["after"].items() if i in mine and a["troops"] and r["before"][i]["troops"] > a["troops"]]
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
        if u["mine"] and u.get("scattered") and "戻せる兵" not in out[-1]:
            out[-1] += f" | 戻せる兵{u['scattered']}"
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
    if v.get("thin"):
        out += ["", f"【瀬戸際】戦える自軍が{cfg['army_break']}隊以下になって{v['thin']}ターン。{cfg['army_break_turns']}ターン続くと総崩れで負ける"]
    if v["score"] and v["score"].get(side):
        sc_ = v["score"][side]
        out += ["", f"今の自軍の判定値: 残る兵{sc_['troops'] * 100:.0f}%、敵本陣への接近度{sc_['approach'] * 100:.0f}%（時間切れになった時に比べる）"]
    traps = [f"({t['pos'][0]},{t['pos'][1]})" for t in v["my_traps"]]
    out += ["", f"罠: {'、'.join(traps) or 'なし'}　見せ旗: {'、'.join(name[d['by']] + str(tuple(d['pos'])) for d in v['my_decoys']) or 'なし'}　燃えている森: {[tuple(f['pos']) for f in v['fires']] or 'なし'}"]
    return "\n".join(out)


def brief(sc, cfg, side):
    """軍師用の説明書。決まりの部分は、仕様書と同じ文を設定から作る。"""
    a, foe = sc["armies"][side], sc["armies"]["east" if side == "west" else "west"]
    units = "\n".join(f"- {u['id']} {u['name']}（{cfg['arms'][u['arm']]['name']}、{cfg['traits'][u['trait']]['name']}）武勇{u['valor']} 統率{u['command']} 知略{u['wit']}　開始{tuple(u['pos'])}　{u['persona']}　技「{u['skill']['name']}」{skill(u, cfg)}" for u in a["units"])
    grid = lambda rows: "\n".join(f"{y:2} {r}" for y, r in enumerate(rows))
    used = {sc["legend"][ch] for r in sc["map"] for ch in r}
    kinds = [k for k in cfg["terrain"] if k in used or k == "burnt" and "forest" in used]
    marks = "　".join(f"{ch} {cfg['terrain'][k]['name']}" for ch, k in sc["legend"].items() if k in used and k != "hq")
    return f"""# {a['name']}の軍師へ

{sc['name']}。{a['name']}{len(a['units'])}隊と敵{len(foe['units'])}隊（1隊1000人）が戦う。本陣は{tuple(a['hq'])}、敵の本陣は{tuple(foe['hq'])}。地図は{len(sc['map'][0])}×{len(sc['map'])}マス、1マス約1km、1ターン1時間。開戦は1日目の朝{cfg['field']['calendar']['start_hour']}時、最大{cfg['max_turns']}ターン。地形は180度の点対称で、条件は対等。
**見えるのは自軍の部隊から見える敵だけ。** 敵の編成も位置も、見えるまで分からない。

{rules(cfg, kinds)}
## 命令書（JSON）
```json
{{"plan": "今の作戦を一文で（120字以内）", "why": "何を読み、なぜそうするか（200字以内）", "hours": 6,
 "orders": [{{"unit": "ID", "action": "move", "target": [20, 18], "then": "ambush", "aim": "この隊の狙い（40字以内）"}}]}}
```
- 書かなかった隊は前の命令を続ける。**最初の命令書には全{len(a['units'])}隊を書く。**
- `then` は着いたあと、仕掛け終えたあとの行動（ambush / hide / defend / trap / decoy / wait、省略時は defend）。
- `hours` は次に命令を出すまでの時間（{cfg.get('council', {}).get('respite', 1)}〜{MAX_HOURS}）。

## 自軍の部隊
{units}

## 地名
{'、'.join(f"{m['name']}({m['pos'][0]},{m['pos'][1]})" for m in sc['landmarks'])}

## 地図（左端は y、x は左から0。{marks}　W 白嶺軍本陣　E 朱浜軍本陣）
```
{grid(sc["map"])}
```

## 標高（0〜5）
```
{grid(sc["height"])}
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


def route(board, at_hand, side, uid, goal):
    """見えている敵を避けて進む道と、かかる時間の見込み。"""
    me = next((u for u in at_hand["units"] if u["id"] == uid), None)
    if me is None or not board.inside(goal):
        return "その隊がいないか、行き先が地図の外"
    board.burnt, foes = {tuple(p) for p in at_hand["burnt"]}, {tuple(p) for p in at_hand["foes"]}
    shut, wary = foes | {tuple(p) for p in at_hand["fires"]}, board.beside(foes)
    allies = {tuple(u["pos"]) for u in at_hand["units"]} - {tuple(me["pos"])}
    at, need, path = tuple(me["pos"]), 0, []
    while at != goal and len(path) < 200:
        nxt = board.next_step(at, goal, shut, allies, "east" == side, me["arm"], wary)
        if nxt is None:
            return "見えている敵か火に塞がれていて、道がない"
        need += board.enter_cost(at, nxt, me["arm"])
        at = nxt
        path.append(at)
    return f"約{-(-need // board.cfg['arms'][me['arm']]['move'])}時間。道筋（見えている敵を避けた今の見込み）: " + " ".join(map(str, [*path[::3], goal]))


def latest(home):
    return max((int(p.stem[5:]) for p in home.glob("view_*.txt")), default=0)


def main():
    if sys.argv[1] == "host":
        p = argparse.ArgumentParser()
        p.add_argument("cmd"), p.add_argument("folder", type=Path)
        p.add_argument("--scenario", default=ROOT / "config/scenario_yatsudani_duel.json")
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
            print(route(board, load(home / "now.json"), home.name, rest[0], (int(rest[1]), int(rest[2]))))


if __name__ == "__main__":
    main()
