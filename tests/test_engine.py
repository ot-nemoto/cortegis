import copy
import json
import tempfile
import unittest
from pathlib import Path

from cortegis import strategists
from cortegis.board import SIDES, Board, dist, pos
from cortegis.engine import new_battle, step
from cortegis.record import load, load_battle, save_battle
from cortegis.runner import advance, ask, run_battle
from cortegis.view import build_view

ROOT = Path(__file__).resolve().parent.parent
CFG = load(ROOT / "config/balance.json")
SC = load(ROOT / "config/scenario_seorigahara.json")
WAIT = {"plan": "", "orders": []}


def orders(*items):
    return {"plan": "試し", "orders": [dict(o) for o in items]}


class Base(unittest.TestCase):
    def setUp(self):
        self.state = new_battle(SC, CFG, 1)
        for u in self.state["units"].values():
            u["trait"] = "calm"
            u["skill"]["chance"] = 0

    def put(self, **places):
        for uid, p in places.items():
            self.state["units"][uid]["pos"] = list(p)


class TestFairness(unittest.TestCase):
    def test_map_is_point_symmetric(self):
        b = Board(SC, CFG)
        for y in range(b.h):
            for x in range(b.w):
                self.assertEqual(b.terrain((x, y)), b.terrain((b.w - 1 - x, b.h - 1 - y)))
        cells = {s: {(u["arm"], *u["pos"]) for u in SC["armies"][s]["units"]} for s in SIDES}
        for s in SIDES:
            self.assertEqual(len(cells[s]), 5)
        # 兵種の構成は同じ（槍2・騎馬2・弓1）、開始位置は点対称
        self.assertEqual(sorted(c[0] for c in cells["west"]), sorted(c[0] for c in cells["east"]))
        self.assertEqual({(b.w - 1 - x, b.h - 1 - y) for _, x, y in cells["west"]}, {(x, y) for _, x, y in cells["east"]})


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_battle_and_different_seed_differs(self):
        a, b, c = (run_battle(SC, CFG, s) for s in (7, 7, 8))
        self.assertEqual(json.dumps(a), json.dumps(b))
        self.assertNotEqual(json.dumps(a), json.dumps(c))

    def test_resume_from_json_every_turn(self):
        """毎ターン状態をJSONに書き出して読み直しても、通しで動かした結果と一致する。"""
        whole = run_battle(SC, CFG, 11)
        state, records = new_battle(SC, CFG, 11), []
        while state["result"] is None:
            generals = {s: strategists.create("rule") for s in SIDES}
            state, rec = advance(json.loads(json.dumps(state)), json.loads(json.dumps(records)), SC, CFG, generals)
            records.append(rec)
        self.assertEqual(json.dumps(whole["records"]), json.dumps(records))

    def test_save_and_load(self):
        b = run_battle(SC, CFG, 3)
        with tempfile.TemporaryDirectory() as d:
            save_battle(d, b, SC, CFG)
            self.assertEqual(load_battle(d)["records"], json.loads(json.dumps(b["records"])))


class TestInvariants(unittest.TestCase):
    def test_every_turn_is_consistent(self):
        for seed in range(20, 32):
            b = run_battle(SC, CFG, seed)
            prev = {i: u["troops"] for i, u in b["initial"]["units"].items()}
            self.assertLessEqual(len(b["records"]), CFG["max_turns"])
            for r in b["records"]:
                cells = [tuple(a["pos"]) for a in r["after"].values() if a["state"] != "destroyed"]
                self.assertEqual(len(cells), len(set(cells)), "同じマスに二隊いる")
                for i, a in r["after"].items():
                    self.assertGreaterEqual(a["troops"], 0)
                    self.assertLessEqual(a["troops"], prev[i])
                    self.assertTrue(0 <= a["morale"] <= 100)
                    self.assertEqual(r["before"][i]["troops"], prev[i])
                    prev[i] = a["troops"]
                ids = {o["unit"] for s in SIDES for o in r["armies"][s]["orders"]}
                self.assertEqual(ids, {i for i, a in r["before"].items() if a["state"] in ("normal", "wavering")})


class TestOrders(Base):
    def test_bad_orders_become_wait_and_are_recorded(self):
        bad = orders({"unit": "takatori", "action": "fly"}, {"unit": "fukami", "action": "attack", "target": "nobody"},
                     {"unit": "hayase", "action": "move", "target": [99, 0]}, {"unit": "nada", "action": "wait"},
                     {"unit": "sawatari", "action": "attack", "target": "fukami"})
        after, rec = step(self.state, {"west": bad, "east": WAIT}, SC, CFG)
        got = {o["unit"]: o["action"] for o in rec["armies"]["west"]["orders"]}
        self.assertEqual(set(got.values()), {"wait"})
        self.assertEqual(len(got), 5)
        self.assertEqual(len([e for e in rec["events"] if e["type"] == "invalid_order" and e["side"] == "west"]), 6)
        for i, u in after["units"].items():
            self.assertEqual(u["pos"], self.state["units"][i]["pos"])

    def test_garbage_replies_never_crash(self):
        junk = [None, "text", 3, [], {}, {"orders": "x"}, {"orders": [None, 1, {"unit": []}, {"unit": "takatori", "action": []},
                {"unit": "fukami", "action": "attack", "target": {}}, {"unit": "hayase", "action": "move", "target": [1.5, True]}]},
                {"plan": 5, "memo": {}, "orders": [{"unit": "takatori", "action": "wait", "aim": 9}]}]
        for j in junk:
            after, _ = step(self.state, {"west": j, "east": j}, SC, CFG)
            json.dumps(after)

    def test_strategist_failure_is_wait(self):
        class Broken:
            def decide(self, view):
                raise TimeoutError("応答なし")
        after, rec = step(self.state, {"west": ask(Broken(), {}), "east": WAIT}, SC, CFG)
        self.assertTrue(all(o["action"] == "wait" for o in rec["armies"]["west"]["orders"]))

    def test_view_hides_enemy_orders(self):
        generals = {s: strategists.create("rule") for s in SIDES}
        state, rec = advance(self.state, [], SC, CFG, generals)
        rec["armies"]["east"]["plan"] = "東の秘策"
        for o in rec["armies"]["east"]["orders"]:
            o["aim"] = "東の秘密の狙い"
        for x in rec["order_results"]:
            if x["side"] == "east":
                x["aim"] = "東の秘密の狙い"
        state["memo"]["east"] = "東の覚え書き"
        text = json.dumps(build_view(state, SC, CFG, "west", [rec]), ensure_ascii=False)
        for secret in ("東の秘策", "東の秘密の狙い", "東の覚え書き"):
            self.assertNotIn(secret, text)

    def test_step_does_not_change_input(self):
        before = copy.deepcopy(self.state)
        step(self.state, {"west": WAIT, "east": WAIT}, SC, CFG)
        self.assertEqual(before, self.state)


class TestCombat(Base):
    def fight(self, atk, dfn, extra=()):
        o = [{"unit": atk, "action": "attack", "target": dfn}] + [{"unit": x, "action": "attack", "target": dfn} for x in extra]
        return step(self.state, {"west": orders(*o), "east": WAIT}, SC, CFG)

    def test_matchup(self):
        for arm in CFG["matchup"]:
            strong = [x for x, v in CFG["matchup"][arm].items() if v > 1]
            self.assertEqual(len(strong), 1)
            self.assertLess(CFG["matchup"][strong[0]][arm], 1)

    def test_pincer_event_and_damage(self):
        self.put(fukami=(8, 4), sawatari=(10, 4), nada=(9, 4), sakomizu=(12, 8), shiomi=(12, 0), isogai=(12, 7), namikawa=(12, 1))
        # (9,4) は森。前後から挟む
        _, one = self.fight("fukami", "nada")
        _, two = self.fight("fukami", "nada", ["sawatari"])
        self.assertFalse([e for e in one["events"] if e["type"] == "pincer"])
        self.assertTrue([e for e in two["events"] if e["type"] == "pincer" and e["full"]])
        d1 = next(c for c in one["clashes"] if "fukami" in c["units"])["factors"]["fukami"]
        d2 = next(c for c in two["clashes"] if "fukami" in c["units"])["factors"]["fukami"]
        self.assertNotIn("挟撃", d1)
        self.assertEqual(d2["挟撃"], CFG["combat"]["pincer_attack"])

    def test_leader_effect_is_small(self):
        c = CFG["combat"]["leader_effect"]
        self.assertLessEqual((1 + c) / (1 - c), 1.11)

    def test_hq_capture_ends_battle(self):
        self.put(fukami=(11, 4), shiomi=(12, 0))
        s = self.state
        for u in s["units"].values():
            if u["side"] == "east":
                u["pos"][1] = 0 if u["id"] in ("shiomi", "namikawa", "isogai") else 8
        self.put(shiomi=(12, 0), namikawa=(10, 0), isogai=(8, 0), nada=(12, 8), sakomizu=(8, 8))
        for _ in range(CFG["hq_hold_turns"]):
            self.assertIsNone(s["result"])
            s, _ = step(s, {"west": WAIT, "east": WAIT}, SC, CFG)
        self.assertEqual((s["result"]["how"], s["result"]["winner"]), ("hq_captured", "west"))

    def test_annihilation(self):
        for i in ("nada", "sakomizu", "shiomi", "isogai", "namikawa"):
            self.state["units"][i].update(state="destroyed", troops=0)
        s, _ = step(self.state, {"west": WAIT, "east": WAIT}, SC, CFG)
        self.assertEqual((s["result"]["how"], s["result"]["winner"]), ("army_broken", "west"))

    def test_timeup_judged_by_score(self):
        self.state["turn"] = CFG["max_turns"] - 1
        self.put(takatori=(8, 1))
        s, _ = step(self.state, {"west": WAIT, "east": WAIT}, SC, CFG)
        self.assertEqual((s["result"]["how"], s["result"]["winner"]), ("timeup", "west"))

    def test_contested_cell_goes_to_one(self):
        self.put(fukami=(5, 4), isogai=(7, 4))
        s, rec = step(self.state, {"west": orders({"unit": "fukami", "action": "move", "target": [6, 4]}),
                                   "east": orders({"unit": "isogai", "action": "move", "target": [6, 4]})}, SC, CFG)
        on = [u["id"] for u in s["units"].values() if pos(u) == (6, 4)]
        self.assertEqual(len(on), 1)
        self.assertEqual(dist(pos(s["units"]["fukami"]), pos(s["units"]["isogai"])), 1)


if __name__ == "__main__":
    unittest.main()
