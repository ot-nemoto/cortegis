"""軍師の命令の検証。不正な命令はすべて「待機」に置き換え、理由を返す。"""
from .board import active

ACTIONS = {"attack": "攻撃", "move": "進軍", "defend": "守備", "support": "援護", "retreat": "後退", "wait": "待機"}


def _wait(uid, aim=""):
    return {"unit": uid, "action": "wait", "aim": aim}


def _text(value, limit):
    return value[:limit] if isinstance(value, str) else ""


def validate(state, board, side, reply):
    """軍師の返答を (整えた命令 {部隊ID: 命令}, 作戦, 覚え書き, 不正の一覧) にする。

    どんな壊れた返答が来ても例外を出さない（AI軍師の出力を直接受けるため）。
    """
    units = state["units"]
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
        reason = _check(units, board, side, unit, o)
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
    return orders, _text(reply.get("plan"), 120), _text(reply.get("memo"), 2000), bad


def _check(units, board, side, unit, o):
    action, target = o.get("action"), o.get("target")
    if not isinstance(action, str) or action not in ACTIONS:
        return "知らない命令"
    if action in ("attack", "support"):
        t = units.get(target) if isinstance(target, str) else None
        if t is None or t["state"] == "destroyed":
            return "対象の部隊がいない"
        if action == "attack" and t["side"] == side:
            return "味方を攻撃しようとした"
        if action == "support" and (t["side"] != side or t["id"] == unit["id"]):
            return "援護の対象が味方の別部隊ではない"
    elif action == "move" or (action == "retreat" and target is not None):
        ok = isinstance(target, (list, tuple)) and len(target) == 2 and all(type(v) is int for v in target)
        if not ok or not board.inside(target):
            return "行き先が地図の外か、座標ではない"
    return None
