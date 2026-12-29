"""軍師の命令の検証。不正な命令はすべて「待機」に置き換え、理由を返す。"""
from .board import active, dist

ACTIONS = {"attack": "攻撃", "move": "進軍", "defend": "守備", "support": "援護", "retreat": "後退", "wait": "待機"}
FIELD_ACTIONS = {"ambush": "伏兵", "trap": "罠"}  # 視界のある戦場だけで使える
PLOT_ACTIONS = {"provoke": "挑発", "decoy": "見せ旗", "fire": "火計"}  # 設定に plots がある戦場だけで使える

DRILL_ACTIONS = {"hide": "潜伏", "shoot": "射撃"}  # 設定に drill がある戦場だけで使える


def _wait(uid, aim=""):
    return {"unit": uid, "action": "wait", "aim": aim}


def _text(value, limit):
    return value[:limit] if isinstance(value, str) else ""


def validate(state, board, side, reply):
    """軍師の返答を (整えた命令 {部隊ID: 命令}, 作戦, 覚え書き, 不正の一覧) にする。

    どんな壊れた返答が来ても例外を出さない（AI軍師の出力を直接受けるため）。
    """
    units = state["units"]
    board.set_turn(state["turn"])
    board.load(state)
    fake = board.phantoms(units, state, side)  # 見せ旗への命令も通す。断ると偽物だと漏れてしまう
    seen = board.visible(units, side) | set(fake)
    mine = [u for u in units.values() if u["side"] == side and active(u)]
    bad, orders = [], {}
    if not isinstance(reply, dict):
        bad.append({"unit": None, "reason": "返答の形式が不正", "raw": repr(reply)[:200]})
        reply = {}
    raw = reply.get("orders")
    if not isinstance(raw, list):
        if raw is not None or reply:
            bad.append({"unit": None, "reason": "命令の一覧がない", "raw": repr(raw)[:200]})
        raw = []
    for o in raw:
        uid = o.get("unit") if isinstance(o, dict) else None
        unit = units.get(uid) if isinstance(uid, str) else None
        reason = None
        if unit is None:
            reason = "存在しない部隊への命令"
        elif unit["side"] != side:
            reason = "敵の部隊への命令"
        elif not active(unit):
            reason = "命令を受けられない部隊への命令"
        elif uid in orders:
            reason = "同じ部隊への二重の命令（先の命令を採用）"
        if reason:
            bad.append({"unit": uid if unit else None, "reason": reason, "raw": repr(o)[:200], "ignored": True})
            continue
        reason = _check(units, board, side, unit, o, seen, fake)
        if reason:
            bad.append({"unit": uid, "reason": reason, "raw": repr(o)[:200]})
            orders[uid] = _wait(uid, _text(o.get("aim"), 80))
            continue
        clean = {"unit": uid, "action": o["action"], "aim": _text(o.get("aim"), 80)}
        if o.get("target") is not None:
            t = o["target"]
            clean["target"] = t if isinstance(t, str) else list(t)
        orders[uid] = clean
    for u in mine:
        if u["id"] not in orders:
            bad.append({"unit": u["id"], "reason": "命令がない", "raw": ""})
            orders[u["id"]] = _wait(u["id"])
    return orders, _text(reply.get("plan"), 120), _text(reply.get("memo"), 4000), bad


def _check(units, board, side, unit, o, seen, fake):
    action, target = o.get("action"), o.get("target")
    if not isinstance(action, str) or action not in ACTIONS and not (board.field and action in FIELD_ACTIONS) and action not in board.field.get("plots", {}) \
            and not (board.field.get("drill") and action in DRILL_ACTIONS):
        return "知らない命令"
    if action == "trap":
        if unit.get("traps_made", 0) >= board.field["traps_per_unit"]:
            return "もう罠の材料がない"
        if board.terrain(unit["pos"]) in ("river", "ford", "bridge", "hq"):
            return "罠を仕掛けられない場所"
    if action in ("ambush", "hide") and not board.tdata(unit["pos"]).get("conceal"):
        return "身を隠せない場所"
    if action in ("decoy", "fire") and unit.get(action + "_made", 0) >= board.field["plots"][action]["limit"]:
        return "もう支度の品がない"
    if action == "decoy" and board.terrain(unit["pos"]) in ("river", "ford", "bridge", "hq"):
        return "見せ旗を立てられない場所"
    if action == "fire":
        p = board.field["plots"]["fire"]
        if not (isinstance(target, (list, tuple)) and len(target) == 2 and all(type(v) is int for v in target)) or not board.inside(target):
            return "火を放つ先が地図の外か、座標ではない"
        if not 1 <= dist(unit["pos"], target) <= p["bow_range" if unit["arm"] == "bow" else "range"]:
            return "火が届かない"
        if board.terrain(target) != "forest" or tuple(target) in board.fires:
            return "燃える森ではない"
    if action == "provoke":
        t = units.get(target) if isinstance(target, str) else None
        if t is None or t["side"] == side or t["id"] not in seen or t["id"] not in fake and not active(t):
            return "挑発する相手が見えない"
        if unit.get("provoke_rest", 0) > 0:
            return "挑発は続けて使えない"
        if dist(unit["pos"], fake.get(t["id"], t)["pos"]) > board.field["plots"]["provoke"]["range"]:
            return "声が届かない"
    if action == "shoot" and unit["arm"] != "bow":
        return "弓隊ではない"
    if action in ("attack", "support", "shoot"):
        t = units.get(target) if isinstance(target, str) else None
        if t is None or t["state"] == "destroyed":
            return "対象の部隊がいない"
        if action in ("attack", "shoot") and t["side"] != side and t["id"] not in seen:
            return "見えていない敵への攻撃"
        if action in ("attack", "shoot") and t["side"] == side:
            return "味方を攻撃しようとした"
        if action == "support" and (t["side"] != side or t["id"] == unit["id"]):
            return "援護の対象が味方の別部隊ではない"
    elif action == "move" or (action == "retreat" and target is not None):
        ok = isinstance(target, (list, tuple)) and len(target) == 2 and all(type(v) is int for v in target)
        if not ok or not board.inside(target):
            return "行き先が地図の外か、座標ではない"
    return None
