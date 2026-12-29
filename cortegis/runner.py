"""合戦を最後まで進める。1ターンだけ進める advance() は、将来の毎時実行からもそのまま使える。"""
import copy

from . import strategists
from .board import SIDES
from .engine import new_battle, step
from .view import build_view


def ask(strategist, view):
    """軍師が例外を出しても合戦は止めない。返答なしとして全隊待機になる。"""
    try:
        return strategist.decide(view)
    except Exception as err:  # noqa: BLE001  AI軍師の通信失敗なども含め、すべて受け止める
        return f"軍師の失敗: {type(err).__name__}: {err}"


def advance(state, records, scenario, cfg, generals):
    """両軍師に同じターン開始時の盤面を別々に渡し、返答がそろってから解決する。"""
    views = {s: build_view(state, scenario, cfg, s, records) for s in SIDES}
    replies = {s: ask(generals[s], views[s]) for s in SIDES}
    return step(state, replies, scenario, cfg)


def replay(scenario, cfg, seed, replies):
    """保存した命令書から合戦を再現する。エージェントのように、同じ答えを返すとは限らない軍師のため。"""
    state, records = new_battle(scenario, cfg, seed), []
    for reply in replies:
        state, rec = step(state, reply, scenario, cfg)
        records.append(rec)
    return {"final": state, "records": records}


def run_battle(scenario, cfg, seed, names=None, until=None):
    """until を渡すと、そのターンまでで止める。"""
    names = names or {s: scenario["armies"][s]["strategist"] for s in SIDES}
    generals = {s: strategists.create(names[s]) for s in SIDES}
    state = new_battle(scenario, cfg, seed)
    initial, records = copy.deepcopy(state), []
    while state["result"] is None and (until is None or state["turn"] < until):
        state, rec = advance(state, records, scenario, cfg, generals)
        records.append(rec)
    return {"initial": initial, "final": state, "records": records, "strategists": names}
