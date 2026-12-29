"""軍師に渡す盤面。敵の命令・作戦・覚え書きは一切含めない。"""
import copy

from .board import SIDES, active, alive, dist, foe
from .orders import ACTIONS

_PUBLIC_EVENTS = {"skill", "duel", "rout", "destroyed", "rally", "steadied", "wavering", "isolated", "trapped", "pincer", "rescue",
                  "relief", "landmark", "first_clash", "hq_breach"}


def build_view(state, scenario, cfg, side, records):
    units = []
    for u in state["units"].values():
        if not alive(u):
            continue
        d = {k: copy.deepcopy(u[k]) for k in ("id", "name", "side", "arm", "pos", "troops", "initial", "morale", "state")}
        d["mine"], d["can_order"] = u["side"] == side, u["side"] == side and active(u)
        if u["side"] == side:
            d.update({k: copy.deepcopy(u[k]) for k in ("trait", "persona", "valor", "command", "wit", "wounded", "skill")})
        units.append(d)
    history = []
    for r in records:
        history.append({
            "turn": r["turn"], "my_plan": r["armies"][side]["plan"], "my_orders": copy.deepcopy(r["armies"][side]["orders"]),
            "my_results": [copy.deepcopy(x) for x in r["order_results"] if x["side"] == side],
            "events": [e["text"] for e in r["events"] if e["type"] in _PUBLIC_EVENTS],
            "positions": {i: {"pos": list(a["pos"]), "troops": a["troops"], "state": a["state"]} for i, a in r["after"].items()}})
    return {
        "turn": state["turn"] + 1, "max_turns": cfg["max_turns"], "seed": state["seed"], "side": side,
        "army": scenario["armies"][side]["name"], "enemy_army": scenario["armies"][foe(side)]["name"],
        "my_hq": list(scenario["armies"][side]["hq"]), "enemy_hq": list(scenario["armies"][foe(side)]["hq"]),
        "map": list(scenario["map"]), "legend": dict(scenario["legend"]), "landmarks": copy.deepcopy(scenario["landmarks"]),
        "units": units, "score": copy.deepcopy(state.get("score")), "memo": state["memo"][side], "history": history,
        "actions": ACTIONS,
        "rules": {k: copy.deepcopy(cfg[k]) for k in ("arms", "matchup", "terrain", "combat", "morale", "judge", "hq_hold_turns")}}
