"""軍師に渡す盤面。敵の命令・作戦・覚え書きは一切含めない。"""
import copy

from .board import SIDES, Board, active, alive, foe
from .orders import ACTIONS, DRILL_ACTIONS, FIELD_ACTIONS, PLOT_ACTIONS

_PUBLIC_EVENTS = {"skill", "duel", "rout", "destroyed", "rally", "steadied", "wavering", "isolated", "trapped", "pincer", "rescue",
                  "relief", "landmark", "first_clash", "hq_breach", "ambush", "trap_sprung", "trap_spotted", "night_raid",
                  "provoked", "provoke_failed", "decoy_exposed", "fire", "fire_failed", "burned"}


def build_view(state, scenario, cfg, side, records):
    board = Board(scenario, cfg).set_turn(state["turn"] + 1).load(state)
    plots = board.field.get("plots")
    long = board.field.get("calendar")
    fog, seen = bool(board.field), board.visible(state["units"], side)
    mine = {i for i, u in state["units"].items() if u["side"] == side}
    units, fake = [], board.phantoms(state["units"], state, side)
    for u in state["units"].values():
        if u["id"] in fake:  # 見せ旗は、本物の部隊とまったく同じ形で見える
            u = {**u, "pos": fake[u["id"]]["pos"], "troops": fake[u["id"]]["troops"], "state": "normal", "morale": _flag_morale(fake[u["id"]], state["turn"], cfg)}
        elif not alive(u) or (u["id"] not in mine and u["id"] not in seen):
            continue
        d = {k: copy.deepcopy(u[k]) for k in ("id", "name", "side", "arm", "pos", "troops", "initial", "morale", "state")}
        d["mine"], d["can_order"] = u["side"] == side, u["side"] == side and active(u)
        if u["side"] == side:
            d.update({k: copy.deepcopy(u[k]) for k in ("trait", "persona", "valor", "command", "wit", "wounded", "skill")})
            if long:
                d.update(fatigue=u.get("fatigue", 0), scattered=u.get("scattered", 0))
            if plots:
                d.update(provoke_rest=u.get("provoke_rest", 0), provoked_by=(u.get("angry") or {}).get("by"), decoys_made=u.get("decoy_made", 0), fires_made=u.get("fire_made", 0))
        units.append(d)
    history = []
    for r in records[-long["history_turns"]:] if long else records:
        history.append({
            "turn": r["turn"], "my_plan": r["armies"][side]["plan"], "my_orders": copy.deepcopy(r["armies"][side]["orders"]),
            "my_results": [copy.deepcopy(x) for x in r["order_results"] if x["side"] == side],
            "events": [e["text"] for e in r["events"] if _told(e, side, mine, fog)],
            "positions": {i: {"pos": list(a["pos"]), "troops": a["troops"], "state": a["state"]} for i, a in r["after"].items()
                          if not fog or i in mine or i in r["seen"][side]}})
        for x in history[-1]["my_results"]:
            if x.get("note") == "見せ旗を本物と信じて追っている":  # 記録には残すが、だまされている軍師には明かさない
                x["note"] = "追っている途中"
        if plots:  # 騙されていた間は、見えていたとおりの位置を渡す
            for d in r["decoys"]:
                if d["by"] in r["fooled"][side]:
                    history[-1]["positions"][d["by"]] = {"pos": list(d["pos"]), "troops": d["troops"], "state": "normal"}
    score = copy.deepcopy(state.get("score"))
    extra = {}
    if fog:
        score = {side: score[side]} if score else None
        extra = {"height": list(scenario["height"]), "field": copy.deepcopy(board.field),
                 "last_seen": {i: k for i, k in copy.deepcopy(state["known"][side]).items() if i not in seen and i not in fake and k["state"] != "destroyed"},
                 "my_traps": [copy.deepcopy(t) for t in state["traps"] if t["side"] == side],
                 "traps_made": {i: state["units"][i].get("traps_made", 0) for i in sorted(mine)}}
    if plots:
        extra.update(fires=[{"pos": list(f["pos"]), "left": f["left"]} for f in state["fires"]], burnt=[list(p) for p in state["burnt"]],
                     hq_hold=dict(state["hq_hold"]), my_decoys=[copy.deepcopy(d) for d in state["decoys"] if d["side"] == side])
    if state.get("thin"):
        extra["thin"] = state["thin"][side]
    if long:
        extra.update(day=board.day, hour=board.hour, night=board.night, landmark_owner=dict(state["landmark_owner"]))
    return {
        **extra,
        "turn": state["turn"] + 1, "max_turns": cfg["max_turns"], "seed": state["seed"], "side": side,
        "army": scenario["armies"][side]["name"], "enemy_army": scenario["armies"][foe(side)]["name"],
        "my_hq": list(scenario["armies"][side]["hq"]), "enemy_hq": list(scenario["armies"][foe(side)]["hq"]),
        "map": list(scenario["map"]), "legend": dict(scenario["legend"]), "landmarks": copy.deepcopy(scenario["landmarks"]),
        "units": units, "score": score, "memo": state["memo"][side], "history": history,
        "actions": {**ACTIONS, **(FIELD_ACTIONS if fog else {}), **(PLOT_ACTIONS if plots else {}), **(DRILL_ACTIONS if board.field.get("drill") else {})},
        "rules": {k: copy.deepcopy(cfg[k]) for k in ("arms", "matchup", "terrain", "combat", "morale", "judge", "hq_hold_turns")}}


def _flag_morale(d, turn, cfg):
    """見せ旗に見える士気。立てた隊の士気から始まり、休んでいる隊と同じように少しずつ上がる。"""
    if "morale" not in d:
        return 72  # 古い決まりの戦では、いつも同じ値だった
    m = cfg["morale"]
    return round(max(d["morale"], min(100, m["cap_base"] + 60 * d["troops"] / d["initial"], d["morale"] + (turn - d["turn"]) * m["rest"])), 1)


def _told(e, side, mine, fog):
    """軍師に伝わる出来事か。視界のある戦場では、自軍の部隊が関わったものと、自軍が仕掛けた罠だけ。"""
    if not fog:
        return e["type"] in _PUBLIC_EVENTS
    if e["type"] in ("trap_set", "sighted", "decoy_set", "crumbling", "recovered"):
        return e["side"] == side
    ids = [e.get(k) for k in ("unit", "target", "by", "loser", "winner")] + e.get("attackers", []) + e.get("units", [])
    return e["type"] in _PUBLIC_EVENTS and any(i in mine for i in ids if i)
