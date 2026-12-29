"""実際の時刻に合わせて進む合戦。

何ターン目まで進めるかは、開戦の日時からの経過だけで決める。
だから、毎時の実行が遅れても抜けても次の実行で追いつき、同じ時刻に二度動かしても余分には進まない。
"""
import copy
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import strategists
from .board import SIDES
from .engine import new_battle
from .record import load_battle, save_battle
from .runner import advance

JST = timezone(timedelta(hours=9))


def _time(text):
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=JST)


def start(folder, scenario, cfg, at=None, seed=None):
    """開戦前の状態を保存する。すでに合戦があるフォルダーには書かない。"""
    if (Path(folder) / "battle.json").exists():
        raise SystemExit(f"{folder} にはすでに合戦の記録がある。別のフォルダーを指定してほしい")
    hour = cfg.get("field", {}).get("calendar", {}).get("start_hour", 6)
    if at:
        when = _time(at)
    else:
        now = datetime.now(JST)
        when = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        when += timedelta(days=when <= now)
    state = new_battle(scenario, cfg, random.SystemRandom().randrange(1, 10 ** 6) if seed is None else seed)
    b = {"initial": copy.deepcopy(state), "final": state, "records": [], "live": {"start": when.isoformat(), "minutes": 60},
         "strategists": {s: scenario["armies"][s]["strategist"] for s in SIDES}}
    save_battle(folder, b, scenario, cfg)
    return b


def due(live, now):
    """今の時刻までに終わっているべきターン数。開戦と同時に1ターン目が動く。"""
    passed = now - _time(live["start"])
    return 0 if passed < timedelta(0) else int(passed / timedelta(minutes=live["minutes"])) + 1


def tick(folder, now=None):
    """追いつくまで進めて保存する。(進めたターン数, 合戦) を返す。"""
    b = load_battle(folder)
    goal = due(b["live"], _time(now) if now else datetime.now(timezone.utc))
    generals = {s: strategists.create(b["strategists"][s]) for s in SIDES}
    done = 0
    while b["final"]["result"] is None and b["final"]["turn"] < goal:
        b["final"], rec = advance(b["final"], b["records"], b["scenario"], b["config"], generals)
        b["records"].append(rec)
        done += 1
    if done:
        save_battle(folder, b, b["scenario"], b["config"])
    return done, b
