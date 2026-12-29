"""軍師に渡す盤面。敵の命令・作戦・覚え書きは一切含めない。"""
import copy

from .board import SIDES, Board, active, alive, foe
from .orders import ACTIONS, FIELD_ACTIONS

_PUBLIC_EVENTS = {"skill", "duel", "rout", "destroyed", "rally", "steadied", "wavering", "isolated", "trapped", "pincer", "rescue",
                  "relief", "landmark", "first_clash", "hq_breach", "ambush", "trap_sprung", "trap_spotted", "night_raid"}


def build_view(state, scenario, cfg, side, records):
    board = Board(scenario, cfg).set_turn(state["turn"] + 1)
    long = board.field.get("calendar")
    fog, seen = bool(board.field), board.visible(state["units"], side)
    mine = {i for i, u in state["units"].items() if u["side"] == side}
    units = []
    for u in state["units"].values():
        if not alive(u) or (u["id"] not in mine and u["id"] not in seen):
            continue
        d = {k: copy.deepcopy(u[k]) for k in ("id", "name", "side", "arm", "pos", "troops", "initial", "morale", "state")}
        d["mine"], d["can_order"] = u["side"] == side, u["side"] == side and active(u)
        if u["side"] == side:
            d.update({k: copy.deepcopy(u[k]) for k in ("trait", "persona", "valor", "command", "wit", "wounded", "skill")})
            if long:
                d.update(fatigue=u.get("fatigue", 0), scattered=u.get("scattered", 0))
        units.append(d)
    history = []
    for r in records[-long["history_turns"]:] if long else records:
        history.append({
            "turn": r["turn"], "my_plan": r["armies"][side]["plan"], "my_orders": copy.deepcopy(r["armies"][side]["orders"]),
            "my_results": [copy.deepcopy(x) for x in r["order_results"] if x["side"] == side],
            "events": [e["text"] for e in r["events"] if _told(e, side, mine, fog)],
            "positions": {i: {"pos": list(a["pos"]), "troops": a["troops"], "state": a["state"]} for i, a in r["after"].items()
                          if not fog or i in mine or i in r["seen"][side]}})
    score = copy.deepcopy(state.get("score"))
    extra = {}
    if fog:
        score = {side: score[side]} if score else None
        extra = {"height": list(scenario["height"]), "field": copy.deepcopy(board.field),
                 "last_seen": {i: k for i, k in copy.deepcopy(state["known"][side]).items() if i not in seen and k["state"] != "destroyed"},
                 "my_traps": [copy.deepcopy(t) for t in state["traps"] if t["side"] == side],
                 "traps_made": {i: state["units"][i].get("traps_made", 0) for i in sorted(mine)}}
    if long:
        extra.update(day=board.day, hour=board.hour, night=board.night, landmark_owner=dict(state["landmark_owner"]))
    return {
        **extra,
        "turn": state["turn"] + 1, "max_turns": cfg["max_turns"], "seed": state["seed"], "side": side,
        "army": scenario["armies"][side]["name"], "enemy_army": scenario["armies"][foe(side)]["name"],
        "my_hq": list(scenario["armies"][side]["hq"]), "enemy_hq": list(scenario["armies"][foe(side)]["hq"]),
        "map": list(scenario["map"]), "legend": dict(scenario["legend"]), "landmarks": copy.deepcopy(scenario["landmarks"]),
        "units": units, "score": score, "memo": state["memo"][side], "history": history,
        "actions": {**ACTIONS, **(FIELD_ACTIONS if fog else {})},
        "rules": {k: copy.deepcopy(cfg[k]) for k in ("arms", "matchup", "terrain", "combat", "morale", "judge", "hq_hold_turns")}}


def _told(e, side, mine, fog):
    """軍師に伝わる出来事か。視界のある戦場では、自軍の部隊が関わったものと、自軍が仕掛けた罠だけ。"""
    if not fog:
        return e["type"] in _PUBLIC_EVENTS
    if e["type"] in ("trap_set", "sighted"):
        return e["side"] == side
    ids = [e.get(k) for k in ("unit", "target", "by", "loser", "winner")] + e.get("attackers", []) + e.get("units", [])
    return e["type"] in _PUBLIC_EVENTS and any(i in mine for i in ids if i)
