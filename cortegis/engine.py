"""合戦エンジン。

new_battle() で最初の状態を作り、step() で1ターン進める。どちらも入出力はJSONにできる辞書だけで、
乱数は「種とターン番号」から毎回作り直す。途中の状態をJSONで保存し、別の実行で続きから進めても結果は同じ。
"""
import copy
import random

from .board import DIRS, SIDES, Board, active, alive, dist, foe, pos
from .orders import ACTIONS, DRILL_ACTIONS, FIELD_ACTIONS, validate, PLOT_ACTIONS

ACTION_NAME = {**ACTIONS, **FIELD_ACTIONS, **PLOT_ACTIONS, **DRILL_ACTIONS}
STATE_NAME = {"normal": "通常", "wavering": "壊走寸前", "routed": "壊走", "destroyed": "潰滅"}


def new_battle(scenario, cfg, seed):
    units = {}
    for side in SIDES:
        for src in scenario["armies"][side]["units"]:
            u = copy.deepcopy(src)
            u.update(side=side, state="normal", initial=src["troops"], wounded=False, isolated=False)
            units[u["id"]] = u
    state = {"scenario": scenario["id"], "seed": seed, "turn": 0, "units": units, "memo": {s: "" for s in SIDES},
            "hq_hold": {s: 0 for s in SIDES}, "landmark_owner": {}, "rivalries": {}, "first_clash": False, "result": None}
    if cfg.get("field"):
        state.update(traps=[], known={s: {} for s in SIDES})
        if cfg["field"].get("plots"):
            state.update(decoys=[], fires=[], burnt=[])
    if cfg.get("army_break_turns"):
        state["thin"] = {s: 0 for s in SIDES}  # 戦える隊が足りない時間が、何ターン続いているか
    return state


def step(state, replies, scenario, cfg):
    """両軍師の返答 {"west":…, "east":…} を同時に解決し、(次の状態, ターン記録) を返す。元の状態は変えない。"""
    return _Turn(copy.deepcopy(state), scenario, cfg).run(replies)


def pair_key(a, b):
    return "|".join(sorted((a, b)))


class _Turn:
    def __init__(self, state, scenario, cfg):
        self.s, self.cfg = state, cfg
        self.board = Board(scenario, cfg)
        state["turn"] += 1
        self.turn = state["turn"]
        self.rng = random.Random(f"{state['seed']}:{self.turn}")
        self.units = state["units"]
        self.scorched = set()  # このターンに火で焼かれた隊。同じターンに二度は焼かれない
        self.events, self.clashes, self.results = [], [], []
        self.moved = {i: 0 for i in self.units}
        self.field = self.board.field
        self.long = self.field.get("calendar")  # 何日も続く戦だけの決まり（昼夜、疲れ、回復）
        self.board.set_turn(self.turn)
        self.board.load(state)
        self.plots = self.field.get("plots")
        self.drill = self.field.get("drill")  # 味方のあいだを通り抜ける、敵を避けて進むなどの決まり
        self.fooled0 = {s: self.board.phantoms(self.units, state, s) for s in SIDES}
        self.fought0 = {i for i, u in self.units.items() if u.get("fought")}
        self.seen0 = {s: self.board.visible(self.units, s) for s in SIDES}
        self.hidden0 = {i for i, u in self.units.items() if alive(u) and i not in self.seen0[foe(u["side"])]
                        and self.board.tdata(u["pos"]).get("conceal")} if self.field else set()
        self.start = {i: {"pos": list(u["pos"]), "troops": u["troops"], "morale": u["morale"], "state": u["state"]}
                      for i, u in self.units.items()}
        self.dealt = {i: {} for i in self.units}   # dealt[a][b] = a が b に与えた損害
        self.taken = {i: {} for i in self.units}
        self.blocked_by = {}
        self.stance = {}
        self.pinched = {}
        self.guard = {}
        self.skill_used = set()

    # ---- 共通 ----
    def n(self, uid):
        return self.units[uid]["name"]

    def ev(self, kind, text, **data):
        e = {"id": f"t{self.turn:02d}-{len(self.events) + 1:02d}", "type": kind,
             "drama": self.cfg["drama"].get(kind, 0), "text": text}
        e.update(data)
        self.events.append(e)
        return e

    def foes(self, u, reach=1, only_active=False):
        return [v for v in self.units.values() if v["side"] != u["side"] and alive(v)
                and (active(v) or not only_active) and dist(pos(u), pos(v)) <= reach]

    def friends(self, u, reach=99):
        return [v for v in self.units.values() if v["side"] == u["side"] and v is not u and active(v)
                and dist(pos(u), pos(v)) <= reach]

    def shift(self, u, amount):
        cap = min(100, self.cfg["morale"]["cap_base"] + 60 * u["troops"] / u["initial"])
        # 上限は「上がる」ときだけ効かせる。すでに上限を超えている士気を削ることはしない
        new = u["morale"] + amount
        if amount > 0:
            new = min(new, max(cap, u["morale"]))
        u["morale"] = round(max(0, min(100, new)), 1)

    def in_danger(self, u):
        return active(u) and (u["state"] == "wavering" or u["morale"] <= 32 or
                              len(self.foes(u, 1, True)) >= 2) and bool(self.foes(u, 2, True))

    # ---- 進行 ----
    def run(self, replies):
        side_records = {}
        for side in SIDES:
            orders, plan, memo, bad = validate(self.s, self.board, side, replies.get(side))
            side_records[side] = {"plan": plan, "orders": list(orders.values()), "invalid": bad}
            self.s["memo"][side] = memo
            for b in bad:
                who = self.n(b["unit"]) if b["unit"] else self.board.army_name[side]
                tail = "無視した" if b.get("ignored") else "待機として扱った"
                self.ev("invalid_order", f"{who}への命令が不正（{b['reason']}）。{tail}", side=side, unit=b["unit"], reason=b["reason"])
            self.stance.update(copy.deepcopy(orders))
        self.danger0 = {u["id"]: [e["id"] for e in self.foes(u, 1, True)] for u in self.units.values() if self.in_danger(u)}
        self.angry = set()
        if self.plots:
            self.provocations()
        self.personality()
        if self.plots:
            self.light_fires()
        if self.field:
            for uid, o in self.stance.items():
                self.units[uid]["lurking"] = o["action"] in ("ambush", "hide")
        self.movement()
        self.landmarks()
        self.aid_skills()
        self.combat()
        if self.field:
            self.set_traps()
        if self.plots:
            self.burning()
            self.decoys()
        if self.long:
            self.weariness()
        self.morale_phase()
        self.rally()
        self.rescues()
        self.hq_phase()
        self.evaluate(side_records)
        self.judge()
        if self.field:
            self.scout()
        self.s["score"] = self.score()
        return self.s, {
            "turn": self.turn, "armies": side_records, "events": self.events, "clashes": self.clashes,
            "order_results": self.results, "highlights": self.highlights(), "before": self.start,
            "after": {i: {"pos": u["pos"], "troops": u["troops"], "morale": u["morale"], "state": u["state"], "wounded": u["wounded"],
                          "place": self.board.place(u["pos"])} for i, u in self.units.items()},
            **({"day": self.board.day, "hour": self.board.hour, "night": self.board.night,
                "condition": {i: {"fatigue": u.get("fatigue", 0), "scattered": u.get("scattered", 0)} for i, u in self.units.items()}} if self.long else {}),
            "score": self.s["score"], "result": self.s["result"],
            **({"traps": copy.deepcopy(self.s["traps"]), "seen": {s: sorted(self.board.visible(self.units, s)) for s in SIDES}} if self.field else {}),
            **({"decoys": copy.deepcopy(self.s["decoys"]), "fires": copy.deepcopy(self.s["fires"]), "burnt": copy.deepcopy(self.s["burnt"]),
                "fooled": {s: sorted(self.board.phantoms(self.units, self.s, s)) for s in SIDES}, "angry": sorted(self.angry)} if self.plots else {})}

    # ---- 計略（設定に plots がある戦場だけ） ----
    def provocations(self):
        """挑発が効いた相手は、しばらく軍師の命令を聞かず、挑発した隊だけを追いかける。"""
        c = self.plots["provoke"]
        for uid, o in sorted(self.stance.items()):
            if o["action"] != "provoke":
                continue
            u, t = self.units[uid], self.units[o["target"]]
            u["provoke_rest"] = c["cool"]
            sham = self.fooled0[u["side"]].get(t["id"])  # 見せ旗をののしっても返事はない
            if t.get("angry") and not sham:
                continue
            place = self.board.place(sham["pos"] if sham else pos(t))
            if not sham and self.rng.random() < c["base"] + (u["wit"] - t["wit"]) * c["wit"] + c["trait"].get(t["trait"], 0):
                t["angry"] = {"by": uid, "left": c["turns"]}
                self.ev("provoked", f"{u['name']}が{place}の{t['name']}を挑発した。{t['name']}は怒りに任せて{u['name']}隊を追い始めた", unit=t["id"], by=uid, place=place)
            else:
                self.ev("provoke_failed", f"{u['name']}が{place}の{t['name']}を挑発したが、{t['name']}は乗らなかった", unit=uid, target=t["id"], place=place)
        for uid, u in self.units.items():
            u["provoke_rest"] = max(0, u.get("provoke_rest", 0) - 1)
            a = u.get("angry")
            if not a:
                continue
            if not active(u) or not active(self.units[a["by"]]) or a["left"] <= 0:
                u["angry"] = None
                continue
            a["left"] -= 1
            self.angry.add(uid)
            self.stance[uid] = {"unit": uid, "action": "attack", "target": a["by"], "aim": self.stance[uid]["aim"]}

    def light_fires(self):
        c = self.plots["fire"]
        for uid, o in sorted(self.stance.items()):
            if o["action"] != "fire" or tuple(o["target"]) in self.board.fires:
                continue
            u, p = self.units[uid], tuple(o["target"])
            u["fire_made"] = u.get("fire_made", 0) + 1
            place = self.board.place(p)
            if self.rng.random() < c["base"] + u["wit"] * c["wit"]:
                self.s["fires"].append({"pos": list(p), "left": c["burn"], "by": uid})
                self.board.load(self.s)
                self.ev("fire", f"{u['name']}隊が{place}に火を放った", unit=uid, place=place, pos=list(p))
                caught = next((v for v in self.units.values() if alive(v) and pos(v) == p), None)
                if c.get("sudden") and caught:  # 火がついた時に中にいた隊は、逃げる前に焼かれる
                    self.scorch(caught, uid)
            else:
                self.ev("fire_failed", f"{u['name']}隊が{place}に火を放とうとしたが、燃え広がらなかった", unit=uid, place=place)

    def scorch(self, u, by):
        c, place = self.plots["fire"], self.board.place(pos(u))
        self.scorched.add(u["id"])
        lost = int(u["troops"] * c["loss"])
        u["troops"] -= lost
        self.shift(u, c["morale"])
        self.ev("burned", f"{u['name']}隊が{place}で火に巻かれ、{lost}を失った", unit=u["id"], by=by, loss=lost, place=place)

    def burning(self):
        """燃えている森にいる隊は、敵味方を問わず焼かれる。火は隣の森へ燃え移ることがある。"""
        c, fresh, left = self.plots["fire"], [], []
        at = {pos(u): u for u in self.units.values() if alive(u)}
        for f in self.s["fires"]:
            p = tuple(f["pos"])
            u = at.get(p)
            if u and u["troops"] and u["id"] not in self.scorched:
                self.scorch(u, f["by"])
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q = (p[0] + dx, p[1] + dy)
                if self.board.inside(q) and self.board.terrain(q) == "forest" and q not in self.board.fires and q not in fresh and self.rng.random() < c["spread"]:
                    fresh.append(q)
                    left.append({"pos": list(q), "left": c["burn"], "by": f["by"]})
            if f["left"] > 1:
                left.append({**f, "left": f["left"] - 1})
            else:
                self.s["burnt"].append(list(p))
        self.s["fires"] = left
        self.board.load(self.s)

    def decoys(self):
        """見せ旗を立てる。敵が間近に来れば偽物と分かる。"""
        c = self.plots["decoy"]
        for d in list(self.s["decoys"]):
            near = [v for v in self.units.values() if v["side"] != d["side"] and active(v) and dist(pos(v), d["pos"]) <= c["expose"]]
            if near:
                self.s["decoys"].remove(d)
                v, place = min(near, key=lambda v: dist(pos(v), d["pos"])), self.board.place(d["pos"])
                was = "本物の部隊と信じて迫った" if d["seen"] else ""
                self.ev("decoy_exposed", f"{was}{v['name']}隊が{place}で見たものは、{self.n(d['by'])}の立てた見せ旗だった", unit=v["id"], by=d["by"], place=place, fooled=d["seen"])
        for uid, o in sorted(self.stance.items()):
            u = self.units[uid]
            if o["action"] != "decoy" or self.taken[uid] or self.dealt[uid] or not active(u):
                u["decoy_work"] = 0
                continue
            u["decoy_work"] = u.get("decoy_work", 0) + 1
            if u["decoy_work"] >= c["turns"]:
                u["decoy_work"], u["decoy_made"] = 0, u.get("decoy_made", 0) + 1
                self.s["decoys"] = [d for d in self.s["decoys"] if d["by"] != uid]  # 一人が立てておけるのは一つだけ
                self.s["decoys"].append({"pos": list(u["pos"]), "side": u["side"], "by": uid, "troops": u["troops"], "turn": self.turn, "seen": False,
                                         **({"morale": u["morale"], "initial": u["initial"]} if c.get("lively") else {})})
                place = self.board.place(pos(u))
                self.ev("decoy_set", f"{u['name']}隊が{place}に見せ旗を立て、大軍がいるように装った", unit=uid, side=u["side"], place=place)

    # ---- 疲れと回復（何日も続く戦だけ） ----
    def weariness(self):
        """戦いと行軍で疲れ、休むと癒える。本陣や押さえた村で休めば、散った兵の一部が戻る。"""
        c = self.long
        for u in self.units.values():
            if not alive(u):
                continue
            uid, lost = u["id"], sum(self.taken[u["id"]].values())
            busy = bool(lost or self.dealt[uid])
            u["fought"] = busy
            u["scattered"] = u.get("scattered", 0) + int(lost * c["return_rate"])
            tired = u.get("fatigue", 0)
            if busy or self.moved[uid] or u["state"] == "routed":
                tired += (c["tire_fight"] if busy else 0) + (c["tire_march"] if self.moved[uid] else 0) + (c["tire_night"] if self.board.night else 0)
            elif u.get("trap_work") or self.stance[uid]["action"] == "trap":
                tired += c["tire_march"]
            else:
                home = self.shelter(u)
                tired -= c["rest_shelter"] if home else c["rest"]
                if home and u["scattered"]:
                    back = min(u["scattered"], c["return_per_turn"])
                    u["scattered"] -= back
                    u["troops"] = min(u["initial"], u["troops"] + back)
            u["fatigue"] = max(0, min(100, tired))

    def shelter(self, u):
        """休める場所にいるか。自軍の本陣か、自軍が押さえている村の近く。"""
        r = self.long["shelter_range"]
        if dist(pos(u), self.board.hq[u["side"]]) <= r:
            return True
        return any(m.get("kind") == "village" and self.s["landmark_owner"].get(m["id"]) == u["side"] and dist(pos(u), p) <= r
                   for p, m in self.board.landmarks.items())

    # ---- 視界と罠（広い戦場だけ） ----
    def scout(self):
        """新しく見つけた敵を記録し、最後に見た位置を軍ごとに覚えておく。"""
        for side in SIDES:
            known = self.s["known"][side]
            for i in sorted(self.board.visible(self.units, side)):
                u = self.units[i]
                if i not in known:
                    eye = min((v for v in self.units.values() if v["side"] == side and alive(v)), key=lambda v: dist(pos(v), pos(u)))
                    self.ev("sighted", f"{self.board.army_name[side]}の{eye['name']}隊が、{self.board.place(pos(u))}に{u['name']}隊を見つけた",
                            unit=eye["id"], target=i, side=side)
                known[i] = {"pos": list(u["pos"]), "troops": u["troops"], "state": u["state"], "turn": self.turn}
            for i, d in sorted(self.board.phantoms(self.units, self.s, side).items() if self.plots else ()):
                known[i] = {"pos": list(d["pos"]), "troops": d["troops"], "state": "normal", "turn": self.turn}
                if not d["seen"]:
                    d["seen"] = True
                    place = self.board.place(d["pos"])
                    self.ev("decoy_fooled", f"{self.board.army_name[side]}は{place}の見せ旗を、{self.n(i)}隊だと思い込んだ", unit=i, side=side, place=place)

    def spring_trap(self, u):
        """敵の罠に踏み込んだか。踏み込めば足が止まる。知略の高い将は見破ることがある。"""
        f = self.field
        for t in list(self.s["traps"]):
            if t["side"] == u["side"] or dist(pos(u), t["pos"]) > f["trap_radius"]:
                continue
            self.s["traps"].remove(t)
            place, maker = self.board.place(pos(u)), self.n(t["by"])
            if self.rng.random() < u["wit"] * f["trap_spot"]:
                self.ev("trap_spotted", f"{u['name']}が{place}で{maker}の仕掛けた罠を見破り、取り除いた", unit=u["id"], by=t["by"], place=place)
                continue
            lost = int(u["troops"] * f["trap_loss"])
            u["troops"] -= lost
            self.shift(u, f["trap_morale"])
            self.ev("trap_sprung", f"{u['name']}隊が{place}で{maker}の仕掛けた罠にかかり、{lost}を失って足を止められた", unit=u["id"], by=t["by"], loss=lost, place=place)
            return True
        return False

    def set_traps(self):
        for uid, o in self.stance.items():
            u = self.units[uid]
            if o["action"] != "trap" or self.taken[uid] or self.dealt[uid]:
                u["trap_work"] = 0
                continue
            u["trap_work"] = u.get("trap_work", 0) + 1
            if u["trap_work"] >= self.field["trap_turns"]:
                u["trap_work"], u["traps_made"] = 0, u.get("traps_made", 0) + 1
                self.s["traps"].append({"pos": list(u["pos"]), "side": u["side"], "by": uid, "turn": self.turn})
                place = self.board.place(pos(u))
                self.ev("trap_set", f"{u['name']}隊が{place}に罠を仕掛け終えた", unit=uid, side=u["side"], place=place)

    # ---- 性格による逸脱 ----
    def personality(self):
        for uid, order in list(self.stance.items()):
            u = self.units[uid]
            if uid in self.angry:
                continue
            t = self.cfg["traits"][u["trait"]]
            new = None
            if u["trait"] == "rush" and order["action"] in ("defend", "wait", "move", "retreat"):
                near = self.foes(u, t["range"], True)
                if near:
                    e = min(near, key=lambda v: (dist(pos(u), pos(v)), v["troops"]))
                    new, why = {"action": "attack", "target": e["id"]}, f"{e['name']}隊へ打ちかかった"
            elif u["trait"] == "caution" and order["action"] == "attack":
                e = self.units[order["target"]]
                if active(e) and e["troops"] * (50 + e["morale"]) > u["troops"] * (50 + u["morale"]) * t["odds"]:
                    new, why = {"action": "defend"}, f"{e['name']}隊への攻撃を危ぶみ、兵を止めて守りを固めた"
            elif u["trait"] == "chivalry" and order["action"] not in ("support", "retreat"):
                needy = [v for v in self.friends(u, t["range"]) if v["id"] in self.danger0]
                if needy and uid not in self.danger0:
                    v = min(needy, key=lambda v: v["morale"])
                    new, why = {"action": "support", "target": v["id"]}, f"{v['name']}隊の助けに向かった"
            elif u["trait"] == "glory" and order["action"] != "retreat":
                prey = [v for v in self.foes(u, t["range"]) if v["state"] == "routed" and order.get("target") != v["id"]]
                if prey:
                    v = min(prey, key=lambda v: (dist(pos(u), pos(v)), v["troops"]))
                    new, why = {"action": "attack", "target": v["id"]}, f"逃げる{v['name']}隊の首を追った"
            if new and self.rng.random() < t["chance"] * self.field.get("trait_rate", 1):
                new.update(unit=uid, aim=order.get("aim", ""))
                self.stance[uid] = new
                self.ev("defiance", f"{u['name']}は{ACTION_NAME[order['action']]}の命令に従わず、{why}", unit=uid, trait=t["name"],
                        ordered=order["action"], did=new["action"], target=new.get("target"))

    # ---- 移動（全部隊が一歩ずつ同時に動く） ----
    def movement(self):
        mp, first = {}, {}
        for u in self.units.values():
            if not alive(u):
                continue
            uid = u["id"]
            first[uid] = True
            mp[uid] = self.cfg["rout"]["move"] if u["state"] == "routed" else self.cfg["arms"][u["arm"]]["move"]
            sk = u["skill"]
            if sk["phase"] == "move" and active(u) and self.stance[uid]["action"] in ("support", "attack"):
                needy = [v for v in self.friends(u, sk["when"]["ally_danger_within"]) if v["id"] in self.danger0]
                fired = needy and not self.foes(u, 1, True) and self.fire(u)
                # 本当に助けに向かう命令（援護、または味方に接する敵への攻撃）のときだけ効果を出す
                target = self.stance[uid]["target"]
                helped = [v for v in needy if target == v["id"] or target in self.danger0[v["id"]]]
                if fired and helped:
                    mp[uid] += self.field.get("skill_move", sk["effect"]["move"])
                    v = min(helped, key=lambda v: v["morale"])
                    self.skill_event(u, f"危機の{v['name']}隊へ向け、行軍力が{self.field.get('skill_move', sk['effect']['move'])}増した", ally=v["id"])
        if self.long:  # 1時間で越えられない地形は、何時間もかけて越える
            for uid in mp:
                mp[uid] = min(self.long["march_cap"], mp[uid] + self.units[uid].get("march", 0))
        short = self.walk(mp, first)
        if self.long:
            for uid in mp:
                self.units[uid]["march"] = mp[uid] if uid in short else 0
        for u in self.units.values():
            if u["state"] == "routed" and not self.moved[u["id"]] and dist(pos(u), self.board.hq[u["side"]]) > 1:
                self.ev("trapped", f"壊走中の{u['name']}隊は{self.board.place(pos(u))}で退路を塞がれ、逃げられなかった", unit=u["id"],
                        place=self.board.place(pos(u)))

    def walk(self, mp, first):
        short = set()
        for _ in range(int(max(mp.values(), default=0)) + bool(self.long)):
            short = set()
            occ = {pos(u): u for u in self.units.values() if alive(u)}
            want = {}
            for uid, left in mp.items():
                if left <= 0:
                    continue
                nxt = self.want(self.units[uid], occ)
                if nxt is None:
                    continue
                cost = self.board.enter_cost(pos(self.units[uid]), nxt, self.units[uid]["arm"])
                if left >= cost or (first[uid] and not self.long):
                    want[uid] = (nxt, cost)
                else:
                    short.add(uid)
            if not want:
                break
            for uid in self.resolve_steps(want, occ):
                u, (nxt, cost) = self.units[uid], want[uid]
                u["pos"] = list(nxt)
                first[uid] = False
                self.moved[uid] += 1
                mp[uid] = max(0, mp[uid] - cost)
                if self.field and self.spring_trap(u):
                    mp[uid] = 0
            if self.drill:
                short |= self.pass_through([i for i in sorted(want) if pos(self.units[i]) != want[i][0]], want, mp, first)
            for uid in want:  # 敵に接したら足が止まる
                u = self.units[uid]
                if self.moved[uid] and active(u) and self.foes(u, 1, True):
                    mp[uid] = 0
        return short

    def pass_through(self, stuck, want, mp, first):
        """味方につかえた隊が、その列のあいだを通り抜けて向こうの空いたマスへ出る。力が足りない隊は次の時間に持ち越す。"""
        short = set()
        for uid in stuck:
            u, (cell, need) = self.units[uid], want[uid]
            here = pos(u)
            occ = {pos(v): v for v in self.units.values() if alive(v)}
            if uid in self.angry or here == cell or cell not in occ:  # 怒って飛び出した将は、前の味方が止める
                continue
            for _ in range(self.drill["pass"]):
                if cell not in occ or occ[cell]["side"] != u["side"]:
                    break
                u["pos"] = list(cell)
                nxt = self.want(u, occ)
                u["pos"] = list(here)
                if nxt is None or nxt == here:
                    break
                need += self.board.enter_cost(cell, nxt, u["arm"])
                cell = nxt
            if cell in occ:
                continue
            if mp[uid] < need:
                short.add(uid)
                continue
            u["pos"], first[uid] = list(cell), False
            self.moved[uid] += 1
            mp[uid] -= need
            if self.spring_trap(u):
                mp[uid] = 0
        return short

    def want(self, u, occ):
        """この部隊が次に入りたいマス。動かないなら None。"""
        here = pos(u)
        # 見えていない敵は避けようがない。その場に行き当たって初めて足が止まる
        known = self.seen0[u["side"]]
        enemies = {p for p, v in occ.items() if v["side"] != u["side"] and (v["id"] in known or dist(p, here) <= 1)}
        allies = {p for p, v in occ.items() if v["side"] == u["side"] and p != here}
        detour = self.drill.get("detour", 0) if self.drill and u["id"] not in self.angry and self.reach(u) == 1 else 0  # 第3版から。怒って追う隊は、前の味方が止める

        def step_to(goal):
            held = allies & self.board.beside([goal]) if detour else ()
            return self.board.next_step(here, goal, enemies, allies, u["side"] == "east", u["arm"], (), held, detour)
        if self.board.fires:  # 火の中へは踏み込まない
            enemies |= {p for p in self.board.fires if p != here}
        home = self.board.hq[u["side"]]
        wary = set()
        if self.drill:  # 見せ旗も本物と同じように避ける。避けなければ偽物だと漏れてしまう
            shams = [tuple(d["pos"]) for d in self.fooled0[u["side"]].values()] if self.plots else []
            wary = self.board.beside([p for p, v in occ.items() if p in enemies] + shams)
        steer = lambda goal, extra=(): self.board.next_step(here, goal, enemies | set(extra), allies, u["side"] == "east", u["arm"], wary)
        if u["state"] == "routed":
            return None if dist(here, home) <= 1 else steer(home, {home})
        o = self.stance[u["id"]]
        act = o["action"]
        if here in self.board.fires and act in ("wait", "defend", "trap", "ambush", "provoke", "decoy", "fire", "hide", "shoot"):  # 火に追われて逃げ出す
            near = [(here[0] + dx, here[1] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            near = [q for q in near if self.board.inside(q) and q not in enemies and q not in allies]
            return min(near, key=lambda q: (self.board.enter_cost(here, q, u["arm"]), dist(q, home), q), default=None)
        if act in ("wait", "defend", "trap", "provoke", "decoy", "fire", "hide", "shoot"):
            return None
        if act == "ambush":  # 敵が間近に来たときだけ飛び出す
            prey = self.foes(u, self.field["ambush_spring"], True)
            if not prey or dist(here, pos(min(prey, key=lambda v: dist(here, pos(v))))) <= self.reach(u):
                return None
            return step_to(pos(min(prey, key=lambda v: (dist(here, pos(v)), v["troops"]))))
        if act == "support":
            ally = self.units[o["target"]]
            if not alive(ally):
                return None
            threats = self.foes(ally, 1, True)
            if threats:
                t = min(threats, key=lambda v: (dist(here, pos(v)), v["troops"]))
                return None if dist(here, pos(t)) <= self.reach(u) else step_to(pos(t))
            return None if dist(here, pos(ally)) <= 1 else step_to(pos(ally))
        if act == "attack":
            t = self.units[o["target"]]
            if t["id"] in self.fooled0[u["side"]] and u["id"] not in self.angry:
                goal = tuple(self.fooled0[u["side"]][t["id"]]["pos"])
                return None if dist(here, goal) <= 1 else step_to(goal)
            if not alive(t) or dist(here, pos(t)) <= self.reach(u):
                return None
            return step_to(pos(t))
        if act == "retreat":
            return steer(tuple(o.get("target") or home))
        return steer(tuple(o["target"]))

    def reach(self, u):
        a = self.cfg["arms"][u["arm"]]
        high = self.cfg["terrain"]["hill"]["range_bonus"] if self.board.heights and "hill" in self.board.ground(pos(u)) else 0
        return a["range"] + (max(high, self.board.tdata(pos(u)).get("range_bonus", 0)) if u["arm"] == "bow" else 0)

    def resolve_steps(self, want, occ):
        """同じマスの取り合いは足の速い隊が、互角なら運で勝つ。空かないマスには入れない。"""
        by_cell, granted = {}, set()
        for uid, (cell, _) in want.items():
            by_cell.setdefault(cell, []).append(uid)
        winner = {}
        for cell, ids in by_cell.items():
            ids.sort(key=lambda i: (-self.cfg["arms"][self.units[i]["arm"]]["move"], self.rng.random()))
            winner[cell] = ids[0]
            for i in ids[1:]:
                if self.units[i]["side"] != self.units[ids[0]]["side"]:
                    self.blocked_by[i] = ids[0]
        changed = True
        while changed:
            changed = False
            for cell, uid in winner.items():
                if uid in granted:
                    continue
                holder = occ.get(cell)
                swap = holder and holder["side"] == self.units[uid]["side"] and want.get(holder["id"], (None,))[0] == pos(self.units[uid])
                if holder is None or holder["id"] in granted or (swap and winner.get(want[holder["id"]][0]) == holder["id"]):
                    granted.add(uid)
                    if swap:
                        granted.add(holder["id"])
                    changed = True
                elif holder["side"] != self.units[uid]["side"]:
                    self.blocked_by[uid] = holder["id"]
        return sorted(granted)

    def landmarks(self):
        for p, m in self.board.landmarks.items():
            u = next((v for v in self.units.values() if active(v) and pos(v) == p), None)
            if u and self.s["landmark_owner"].get(m["id"]) != u["side"]:
                old = self.s["landmark_owner"].get(m["id"])
                self.s["landmark_owner"][m["id"]] = u["side"]
                verb = "奪い取った" if old else "押さえた"
                self.ev("landmark", f"{u['name']}隊が{m['name']}を{verb}", unit=u["id"], landmark=m["id"], place=m["name"], taken_from=old)

    # ---- 固有スキル ----
    def fire(self, u):
        if u["id"] in self.skill_used or not active(u):
            return False
        if self.rng.random() < u["skill"]["chance"] * self.field.get("skill_rate", 1):
            self.skill_used.add(u["id"])
            return True
        return False

    def skill_event(self, u, effect, **data):
        return self.ev("skill", f"{u['name']}の「{u['skill']['name']}」が発動。{u['skill']['text']}。{effect}",
                       unit=u["id"], skill=u["skill"]["name"], effect=effect, **data)

    def aid_skills(self):
        for u in self.units.values():
            sk = u["skill"]
            if sk["phase"] != "aid" or not active(u):
                continue
            needy = [v for v in self.friends(u, sk["when"]["ally_within"]) if v["morale"] <= sk["when"]["ally_morale_max"]]
            if needy and self.fire(u):
                v = min(needy, key=lambda v: v["morale"])
                old = v["morale"]
                self.shift(v, sk["effect"]["ally_morale"])
                self.skill_event(u, f"{v['name']}隊の士気が{old:.0f}から{v['morale']:.0f}へ上がった", ally=v["id"])

    def strike_skill(self, u, t, melee):
        w, cap = u["skill"]["when"], self.field.get("moved_cap", 99)
        if u["skill"]["phase"] != "strike" or not active(t):
            return False
        ok = ((not w.get("melee") or melee) and (not w.get("ranged") or not melee)
              and self.moved[u["id"]] >= min(w.get("moved_min", 0), cap) and self.moved[t["id"]] >= min(w.get("target_moved_min", 0), cap)
              and ("terrain" not in w or self.board.ground(pos(u)) & set(w["terrain"]))
              and (not w.get("target_weak") or t["state"] == "wavering" or t["troops"] <= t["initial"] * 0.55)
              and (not w.get("outnumbered") or u["troops"] < t["troops"] * 0.9))
        return bool(ok) and self.fire(u)

    # ---- 戦闘（全部隊の攻撃を同時に計算する） ----
    def combat(self):
        aims = {}
        for u in self.units.values():
            if active(u) and self.stance[u["id"]]["action"] != "retreat":
                t = self.pick(u)
                if t:
                    aims[u["id"]] = t["id"]
        struck_by = {}
        for a, b in aims.items():
            struck_by.setdefault(b, []).append(a)
        for u in self.units.values():  # 自分から攻めなかった隊も、斬りかかられれば応戦する
            if active(u) and u["id"] not in aims:
                near = [i for i in struck_by.get(u["id"], []) if dist(pos(u), pos(self.units[i])) <= 1]
                if near:
                    aims[u["id"]] = max(near, key=lambda i: self.units[i]["troops"])
        struck_by = {}
        for a, b in aims.items():
            struck_by.setdefault(b, []).append(a)
        if not aims:
            return
        for tid, ids in struck_by.items():
            self.check_flank(self.units[tid], [i for i in ids if dist(pos(self.units[i]), pos(self.units[tid])) <= 1])
            t, sk = self.units[tid], self.units[tid]["skill"]
            if sk["phase"] == "guard" and active(t):
                w = sk["when"]
                if len(ids) >= w.get("attackers_min", 1) and ("terrain" not in w or self.board.ground(pos(t)) & set(w["terrain"])) and self.fire(t):
                    self.guard[tid] = sk["effect"]["guard"]
                    cut = round((1 - 1 / self.guard[tid]) * 100)
                    self.shift(t, sk["effect"]["self_morale"])
                    self.skill_event(t, f"このターンに受ける損害を約{cut}%減らし、士気も上がった", foes=ids)
        if self.field:
            self.surprises(aims)
        damage = {}
        for a in sorted(aims):
            damage[a] = self.strike(self.units[a], self.units[aims[a]])
        if not self.s["first_clash"]:
            self.s["first_clash"] = True
            a = max(aims, key=lambda i: damage[i][0])
            self.ev("first_clash", f"{self.n(a)}隊と{self.n(aims[a])}隊がぶつかり、合戦の口火が切られた", unit=a, target=aims[a])
        pairs = {}
        for a, (d, melee, mods) in damage.items():
            b = aims[a]
            self.dealt[a][b] = d
            self.taken[b][a] = d
            pairs.setdefault(pair_key(a, b), {"melee": melee})[a] = mods
        for b in struck_by:
            u = self.units[b]
            total = sum(self.taken[b].values())
            if total > u["troops"]:  # 残兵より多くは討てない。寄せ手ごとに按分する
                for a in self.taken[b]:
                    self.taken[b][a] = self.dealt[a][b] = int(self.taken[b][a] * u["troops"] / total)
                total = u["troops"]
            u["troops"] -= total
        for key, info in pairs.items():
            a, b = key.split("|")
            self.clashes.append({"units": [a, b], "names": [self.n(a), self.n(b)], "melee": info["melee"],
                                 "place": self.board.place(self.units[b]["pos"]),
                                 "damage_by": {a: self.dealt[a].get(b, 0), b: self.dealt[b].get(a, 0)},
                                 "factors": {i: info[i] for i in (a, b) if i in info}})
            r = self.rival(a, b)
            r["turns"].append(self.turn)
            r["damage"][a] += self.dealt[a].get(b, 0)
            r["damage"][b] += self.dealt[b].get(a, 0)
        self.duels(aims)

    def surprises(self, aims):
        """身を隠せる場所で、相手に気づかれていなかった隊の最初の一撃は奇襲になる。"""
        self.surprise, self.raid = set(), set()
        if self.board.night:
            for a, b in sorted(aims.items()):
                if a in self.fought0 or b in self.fought0 or self.stance[a]["action"] not in ("attack", "move") or not active(self.units[b]):
                    continue
                if self.stance[b]["action"] in ("defend", "wait") and b not in self.raid:
                    self.raid.add(a)
                    self.shift(self.units[b], self.long["night_raid_morale"])
                    place = self.board.place(pos(self.units[b]))
                    self.ev("night_raid", f"{self.n(a)}隊が夜の闇にまぎれ、{place}で休む{self.n(b)}隊に夜襲をかけた", unit=a, target=b, place=place)
        by = {}
        for a, b in sorted(aims.items()):
            u, t = self.units[a], self.units[b]
            if a in self.hidden0 and active(t) and self.stance[a]["action"] in ("attack", "ambush", "support", "shoot") and (
                    b in self.seen0[u["side"]] or self.stance[a]["action"] == "ambush") and b not in self.hidden0:
                self.surprise.add(a)
                by.setdefault(b, []).append(a)
        for b, ids in by.items():
            t, place = self.units[b], self.board.place(pos(self.units[b]))
            self.shift(t, self.field["ambush_morale"])
            self.ev("ambush", f"身を隠していた{'と'.join(self.n(i) for i in ids)}の隊が{place}で{t['name']}隊に奇襲をかけた", unit=ids[0], attackers=ids, target=b, place=place)

    def rival(self, a, b):
        key = pair_key(a, b)
        x, y = key.split("|")
        return self.s["rivalries"].setdefault(key, {"names": {x: self.n(x), y: self.n(y)}, "turns": [], "damage": {x: 0, y: 0},
                                                    "duels": [], "routs": []})

    def pick(self, u):
        o = self.stance[u["id"]]
        near = self.foes(u, self.reach(u))
        if self.drill:  # 息をひそめた隊は、間近に来るまで射られない
            quiet = {v["id"] for v in near if self.stance.get(v["id"], {}).get("action") == "hide" and dist(pos(u), pos(v)) > 1}
            if quiet:
                near = [v for v in near if v["id"] not in quiet - self.board.visible(self.units, u["side"])]
        if o["action"] in ("trap", "provoke", "decoy", "fire", "hide") or u["arm"] != "bow" and o["action"] in ("defend", "wait"):
            return None
        if not near:
            return None
        if o["action"] in ("attack", "shoot"):
            t = self.units[o["target"]]
            if t in near:
                return t
        if o["action"] == "support":
            ally = self.units[o["target"]]
            helping = [v for v in near if active(v) and dist(pos(v), pos(ally)) <= 1]
            near = helping or near
        return min(near, key=lambda v: (not active(v), dist(pos(u), pos(v)), v["troops"], v["id"]))

    def check_flank(self, t, melee_ids):
        if len(melee_ids) < 2:
            return
        tp = pos(t)
        d = {(self.units[i]["pos"][0] - tp[0], self.units[i]["pos"][1] - tp[1]) for i in melee_ids}
        full = any((-x, -y) in d for x, y in d)
        self.pinched[t["id"]] = "pincer" if full else "side"
        names = "と".join(self.n(i) for i in melee_ids)
        how = "前後から挟み撃ちにした" if full else "二方向から攻め立てた"
        if active(t):
            self.ev("pincer", f"{names}が{t['name']}隊を{self.board.place(tp)}で{how}", attackers=melee_ids, target=t["id"], full=full,
                    place=self.board.place(tp))

    def leader(self, u, kind):
        v = u["wit"] if kind == "ranged" else u["valor"] if kind == "melee" else u["command"]
        if u["wounded"]:
            v -= self.cfg["duel"]["wound_penalty"]
        return 1 + max(-1, min(1, (v - 50) / 50)) * self.cfg["combat"]["leader_effect"]

    def strike(self, u, t):
        c = self.cfg["combat"]
        melee = dist(pos(u), pos(t)) <= 1
        arm = self.cfg["arms"][u["arm"]]
        m = {"相性": self.cfg["matchup"][u["arm"]][t["arm"]]}
        ter = self.board.tdata(pos(u))
        m["地形"] = round(ter["attack"] * ter.get("attack_by_arm", {}).get(u["arm"], 1) / self.board.tdata(pos(t))["defense"], 3)
        m["将"] = round(self.leader(u, "melee" if melee else "ranged") / self.leader(t, "guard"), 3)
        m["士気"] = round(c["morale_base"] + c["morale_scale"] * u["morale"] / 100, 3)
        m["構え"] = c["stance_attack"].get(self.stance[u["id"]]["action"], 1.0)
        if active(t):
            m["構え"] = round(m["構え"] / c["stance_defense"].get(self.stance[t["id"]]["action"], 1.0), 3)
        else:
            m["追撃"] = c["vs_routed"]
        if t["id"] in self.pinched and melee:
            m["挟撃"] = c["pincer_attack"] if self.pinched[t["id"]] == "pincer" else c["side_attack"]
        if self.board.heights:
            f = self.field
            gap = (self.board.height(pos(u)) - self.board.height(pos(t))) * f["height_attack"]
            m["高低"] = round(1 + max(-f["height_attack_max"], min(f["height_attack_max"], gap)), 3)
            if u["id"] in self.surprise:
                m["奇襲"] = f["ambush_attack"]
        if self.long:
            m["疲れ"] = round(1 - self.long["tired_attack"] * u.get("fatigue", 0) / 100, 3)
            if self.board.night:
                m["夜"] = self.long["night_attack"] if melee else self.long["night_shot"]
            if u["id"] in self.raid:
                m["夜襲"] = self.long["night_raid_attack"]
        m["運"] = round(1 + self.rng.uniform(-1, 1) * c["random_spread"], 3)
        used = self.strike_skill(u, t, melee)
        if used:
            m["スキル"] = u["skill"]["effect"]["attack"]
        if t["id"] in self.guard:
            m["敵スキル"] = round(1 / self.guard[t["id"]], 3)
        d = u["troops"] * c["damage_rate"] * (arm["melee"] if melee else arm["ranged"])
        for v in m.values():
            d *= v
        d = max(1, int(d))
        if used:
            hit = u["skill"]["effect"]["target_morale"]
            self.shift(t, hit)
            self.skill_event(u, f"{t['name']}隊への攻めが{round((m['スキル'] - 1) * 100)}%強まり、相手の士気を{-hit}くじいた", target=t["id"])
        return d, melee, m

    def duels(self, aims):
        c = self.cfg["duel"]
        for a, b in sorted(aims.items()):
            if not (a < b and aims.get(b) == a):
                continue
            u, v = self.units[a], self.units[b]
            if dist(pos(u), pos(v)) > 1 or min(u["valor"], v["valor"]) < c["min_valor"] or min(u["troops"], v["troops"]) <= 0:
                continue
            if self.rng.random() >= c["chance"]:
                continue
            place = self.board.place(pos(v))
            if self.rng.random() < c["draw"]:
                self.rival(a, b)["duels"].append({"turn": self.turn, "winner": None})
                self.ev("duel", f"{u['name']}と{v['name']}が{place}で一騎打ち。決着はつかず、両者引き分けた", units=[a, b], winner=None, place=place)
                continue
            pu, pv = ((x["valor"] - (c["wound_penalty"] if x["wounded"] else 0)) ** 3 for x in (u, v))
            win, lose = (u, v) if self.rng.random() < pu / (pu + pv) else (v, u)
            self.shift(win, c["winner_morale"])
            self.shift(lose, c["loser_morale"])
            hurt = self.rng.random() < c["wound_chance"]
            lose["wounded"] = lose["wounded"] or hurt
            self.rival(a, b)["duels"].append({"turn": self.turn, "winner": win["id"]})
            self.ev("duel", f"{win['name']}と{lose['name']}が{place}で一騎打ち。{win['name']}が勝ち、{lose['name']}は{'手傷を負って' if hurt else '無傷のまま'}退いた",
                    units=[a, b], winner=win["id"], loser=lose["id"], wounded=hurt, place=place)

    # ---- 士気、壊走、潰滅 ----
    def morale_phase(self):
        m, near = self.cfg["morale"], self.cfg["morale"]["near_range"]
        for u in self.units.values():
            if not alive(u):
                continue
            uid = u["id"]
            lost, gave = sum(self.taken[uid].values()), sum(self.dealt[uid].values())
            if lost:
                self.shift(u, -lost / u["initial"] * 100 * m["per_loss_percent"])
            if active(u):
                if uid in self.pinched:
                    self.shift(u, m["pincered"] if self.pinched[uid] == "pincer" else m["side_attacked"])
                if lost > gave:
                    self.shift(u, m["outfought"])
                elif gave > lost:
                    self.shift(u, m["outfighting"])
                if not lost and not gave:
                    self.shift(u, m["rest"] + (m["rest_near_hq"] if dist(pos(u), self.board.hq[u["side"]]) <= 2 else 0))
                alone = not self.friends(u, self.cfg["isolation_range"]) and bool(self.foes(u, 2, True))
                if alone:
                    self.shift(u, m["isolated"])
                    if not u["isolated"]:
                        self.ev("isolated", f"{u['name']}隊が{self.board.place(pos(u))}で孤立した。近くに戦える味方がいない", unit=uid,
                                place=self.board.place(pos(u)), foes=[v["id"] for v in self.foes(u, 2, True)])
                u["isolated"] = alone
        broken = []
        for u in self.units.values():  # まず全隊の崩れを判定し、その後で周囲に影響を広げる
            if not alive(u):
                continue
            if u["troops"] < u["initial"] * self.cfg["combat"]["destroy_ratio"]:
                broken.append((u, "destroyed", u["state"]))
            elif active(u) and (u["morale"] <= m["rout"] or (u["morale"] <= m["waver"] and self.taken[u["id"]]
                                                             and self.rng.random() < m["waver_rout_chance"])):
                if u["skill"]["phase"] == "brink" and self.fire(u):
                    old = u["morale"]
                    u["morale"] = float(u["skill"]["effect"]["set_morale"])
                    self.skill_event(u, f"壊走を免れ、士気が{old:.0f}から{u['morale']:.0f}へ戻った")
                else:
                    broken.append((u, "routed", u["state"]))
        for u, new, old in broken:
            u["state"], u["isolated"] = new, False
        for u, new, old in broken:
            uid = u["id"]
            by = sorted(self.taken[uid], key=lambda i: -self.taken[uid][i])
            top, helpers = (by[0], by[1:]) if by else (None, [])
            place = self.board.place(pos(u))
            if top:
                self.rival(uid, top)["routs"].append({"turn": self.turn, "winner": top, "loser": uid, "how": new})
            with_text = f"（{'・'.join(self.n(i) for i in helpers)}も攻めに加わる）" if helpers else ""
            who = f"{self.n(top)}隊が{u['name']}隊を{place}で" if top else f"{u['name']}隊が{place}で"
            if new == "destroyed":
                u["troops_left"], u["troops"] = u["troops"], 0
                verb = "潰滅させた" if top else "潰滅した"
                exit_ = f"残兵{u['troops_left']}とともに" if u["troops_left"] else "兵をすべて失い、"
                self.ev("destroyed", f"{who}{verb}{with_text}。{u['name']}は{exit_}戦場を離れた", unit=uid, by=top, helpers=helpers,
                        place=place, was=old)
            else:
                verb = "破り、壊走させた" if top else "士気を失い、壊走した"
                self.ev("rout", f"{who}{verb}{with_text}", unit=uid, by=top, helpers=helpers, place=place)
            for v in self.friends(u, near):
                self.shift(v, m["ally_destroyed"] if new == "destroyed" else m["ally_routed_near"])
            for v in self.units.values():
                if v["side"] != u["side"] and active(v):
                    self.shift(v, m["enemy_routed_by_me"] if v["id"] in by else m["enemy_routed_army"])
        self.waver_check()

    def waver_check(self):
        m = self.cfg["morale"]
        for u in self.units.values():
            if u["state"] == "normal" and u["morale"] <= m["waver"]:
                u["state"] = "wavering"
                self.ev("wavering", f"{u['name']}隊の士気が{u['morale']:.0f}まで落ち、壊走寸前となった", unit=u["id"], morale=u["morale"],
                        foes=list(self.taken[u["id"]]))
            elif u["state"] == "wavering" and u["morale"] >= m["steady"]:
                u["state"] = "normal"
                self.ev("steadied", f"壊走寸前だった{u['name']}隊が士気{u['morale']:.0f}まで持ち直した", unit=u["id"], morale=u["morale"])

    def rally(self):
        c = self.cfg["rout"]
        for u in self.units.values():
            if u["state"] != "routed" or self.start[u["id"]]["state"] != "routed":
                continue
            if self.foes(u, 1, True) or self.taken[u["id"]]:
                continue
            p = c["rally_base"] + u["command"] * c["rally_command"]
            p += c["rally_near_hq"] if dist(pos(u), self.board.hq[u["side"]]) <= 2 else 0
            p += c["rally_calm"] if u["trait"] == "calm" else 0
            if self.rng.random() < p:
                u["state"], u["morale"] = "normal", float(c["rally_morale"])
                self.ev("rally", f"壊走していた{u['name']}が{self.board.place(pos(u))}で兵をまとめ直し、残る{u['troops']}で戦列に戻った", unit=u["id"],
                        place=self.board.place(pos(u)), troops=u["troops"])
            else:
                u["troops"] -= int(u["troops"] * c["straggler_loss"])

    def rescues(self):
        """ターンの初めに危なかった味方が、別の隊の働きで敵から逃れられたら「救出」。敵を叩いただけなら「加勢」。"""
        for uid, threats in self.danger0.items():
            u = self.units[uid]
            if not active(u):
                continue
            for e in threats:
                helpers = [i for i in self.taken[e] if i != uid and self.units[i]["side"] == u["side"]]
                if not helpers:
                    continue
                enemy = self.units[e]
                h = max(helpers, key=lambda i: self.taken[e][i])
                fell = not active(enemy)
                share = self.taken[e][h] >= self.taken[e].get(uid, 0)
                if fell and share and not self.foes(u, 1, True):
                    self.ev("rescue", f"{self.n(h)}隊が{enemy['name']}隊を崩し、窮地の{u['name']}隊を救った", unit=h, saved=uid, enemy=e)
                elif not fell and self.start[h]["pos"] != self.units[h]["pos"]:
                    self.ev("relief", f"{self.n(h)}隊が駆けつけ、{u['name']}隊に迫っていた{enemy['name']}隊に攻めかかった", unit=h, ally=uid, enemy=e)

    # ---- 本陣と勝敗 ----
    def hq_phase(self):
        for side in SIDES:  # side = 攻め手
            own = foe(side)
            u = next((v for v in self.units.values() if v["side"] == side and active(v) and pos(v) == self.board.hq[own]), None)
            hold = self.s["hq_hold"]
            hold[side] = hold[side] + 1 if u else 0
            if hold[side] == 1:
                for v in self.units.values():
                    if v["side"] == own and active(v):
                        self.shift(v, self.cfg["morale"]["hq_entered"])
                rest = self.cfg["hq_hold_turns"] - 1
                self.ev("hq_breach", f"{u['name']}隊が{self.board.army_name[own]}の本陣に踏み込んだ。あと{rest}ターン保てば制圧となる", unit=u["id"], side=side)
        self.waver_check()

    def score(self):
        """接近度（敵本陣に近い隊が、両本陣の距離をどれだけ詰めたか）と残存兵力の割合。時間切れの判定に使う。"""
        out, j = {}, self.cfg["judge"]
        full = dist(self.board.hq["west"], self.board.hq["east"])
        for side in SIDES:
            mine = [u for u in self.units.values() if u["side"] == side]
            n = j.get("nearest", 1)  # 近い順に何隊の平均をとるか。足りない分は、少しも近づいていないと数える
            near = sorted(dist(pos(u), self.board.hq[foe(side)]) for u in mine if active(u))[:n]
            approach = sum(max(0.0, 1 - d / full) for d in near) / n
            troops = sum(u["troops"] for u in mine) / sum(u["initial"] for u in mine)
            out[side] = {"approach": round(approach, 3), "troops": round(troops, 3), "active": sum(active(u) for u in mine),
                         "total": round(j["weight_approach"] * approach + j["weight_troops"] * troops, 3)}
        return out

    def judge(self):
        s, names = self.score(), self.board.army_name
        captured = [x for x in SIDES if self.s["hq_hold"][x] >= self.cfg["hq_hold_turns"]]
        rest = self.cfg.get("army_break", 0)  # 戦える部隊がこの数まで減ると総崩れになる
        broken = [x for x in SIDES if s[x]["active"] <= rest]
        need = self.cfg.get("army_break_turns")
        if need:  # しばらく持ちこたえる間に立て直せば、総崩れを免れる
            thin = self.s["thin"]
            for x in SIDES:
                if x in broken:
                    thin[x] += 1
                    if thin[x] == 1 and s[x]["active"]:
                        self.ev("crumbling", f"{names[x]}は戦える部隊が{s[x]['active']}隊に減り、総崩れの瀬戸際に立った。あと{need - 1}ターンのうちに{rest + 1}隊まで立て直せなければ崩れる", side=x)
                elif thin[x]:
                    thin[x] = 0
                    self.ev("recovered", f"{names[x]}は戦える部隊が{s[x]['active']}隊に戻り、総崩れの瀬戸際を脱した", side=x)
            broken = [x for x in broken if thin[x] >= need or not s[x]["active"]]
        winner = how = None
        if captured:
            how = "hq_captured"
            winner = captured[0] if len(captured) == 1 else self.by_score(s)
        elif broken:
            how = "army_broken"
            winner = foe(broken[0]) if len(broken) == 1 else self.by_score(s)
        elif self.turn >= self.cfg["max_turns"]:
            how, winner = "timeup", self.by_score(s)
        if not how:
            return
        if how == "hq_captured" and winner:
            text = f"{names[winner]}が{names[foe(winner)]}の本陣を制圧した。{names[winner]}の勝利"
        elif how == "army_broken" and winner and s[foe(winner)]["active"]:
            text = f"{names[foe(winner)]}は戦える部隊が残り{s[foe(winner)]['active']}隊となり、総崩れとなった。{names[winner]}の勝利"
        elif how == "army_broken" and winner:
            text = f"{names[foe(winner)]}に戦える部隊がなくなった。{names[winner]}の勝利"
        else:
            detail = "、".join(f"{names[x]}は接近度{s[x]['approach'] * 100:.0f}%・残存兵力{s[x]['troops'] * 100:.0f}%" for x in SIDES)
            head = "日没の判定。" if how == "timeup" else "両軍が同時に決着の条件を満たした。"
            text = f"{head}{detail}。" + (f"{names[winner]}の判定勝ち" if winner else "引き分け")
        self.s["result"] = {"winner": winner, "how": how, "turn": self.turn, "text": text}
        self.ev(how, text, winner=winner)

    def by_score(self, s):
        gap = s["west"]["total"] - s["east"]["total"]
        return None if abs(gap) < self.cfg["judge"]["draw_margin"] else ("west" if gap > 0 else "east")

    # ---- 軍師の狙いと結果のずれ ----
    def evaluate(self, side_records):
        defied = {e["unit"] for e in self.events if e["type"] == "defiance"} | self.angry
        for side in SIDES:
            for o in side_records[side]["orders"]:
                uid = o["unit"]
                u = self.units[uid]
                outcome, note = self.outcome(u, o, uid in defied)
                r = {"unit": uid, "name": u["name"], "side": side, "action": o["action"], "target": o.get("target"), "aim": o["aim"],
                     "outcome": outcome, "note": note}
                self.results.append(r)
                if outcome in ("失敗", "阻止") and uid not in defied:
                    self.ev("gap", f"{self.board.army_name[side]}の狙い「{o['aim']}」は外れた。{note}", unit=uid, aim=o["aim"], outcome=outcome)

    def outcome(self, u, o, defied):
        uid, act = u["id"], o["action"]
        gave, lost = sum(self.dealt[uid].values()), sum(self.taken[uid].values())
        if defied:
            return "逸脱", f"{u['name']}が命令に従わなかった"
        if not active(u):
            return "失敗", f"{u['name']}隊は{'潰滅した' if u['state'] == 'destroyed' else '壊走した'}"
        stopper = self.blocked_by.get(uid) or next((e["id"] for e in self.foes(u, 1, True)), None)
        if act == "attack":
            t = self.units[o["target"]]
            if t["id"] in self.dealt[uid]:
                if not active(t):
                    return "成就", f"{t['name']}隊は{'潰滅した' if t['state'] == 'destroyed' else '壊走した' if self.start[t['id']]['state'] != 'routed' else '壊走を続けている'}"
                back = self.dealt[t["id"]].get(uid, 0)
                a = self.dealt[uid][t["id"]]
                if back > a * 1.3:
                    return "苦戦", f"{t['name']}隊に損害{a}を与えたが、{back}を失った"
                return "前進", f"{t['name']}隊に損害{a}を与え、{back}を失った"
            if t["id"] in self.fooled0[u["side"]]:
                return "途上", "見せ旗を本物と信じて追っている" if self.board.phantoms(self.units, self.s, u["side"]).get(t["id"]) else "追っていた相手は見せ旗だった"
            if stopper and stopper != t["id"]:
                return "阻止", f"{t['name']}隊に届く前に、{self.n(stopper)}隊に行く手を阻まれた"
            return "途上", f"{t['name']}隊にはまだ届かなかった"
        if act == "move":
            if tuple(o["target"]) == pos(u):
                return "成就", f"{self.board.place(pos(u))}に着いた"
            if stopper:
                return "阻止", f"{self.n(stopper)}隊に行く手を阻まれた"
            return "途上", f"{self.board.place(pos(u))}まで進んだ" if self.moved[uid] else "動けなかった"
        if act == "support":
            ally = self.units[o["target"]]
            if not active(ally):
                return "失敗", f"{ally['name']}隊を支えきれなかった"
            return ("成就", f"{ally['name']}隊を支えた") if gave else ("途上", f"{ally['name']}隊のもとへ向かっている")
        if act == "ambush":
            return ("成就", "潜んでいた場所から打って出た") if gave else ("途上", "息をひそめて待っている")
        if act == "hide":
            return ("苦戦", f"見つかって攻められ、{lost}を失った") if lost else ("成就", "息をひそめてやり過ごしている")
        if act == "shoot":
            return ("前進", f"その場から射て、損害{gave}を与えた") if gave else ("途上", "矢の届く所に敵がいない")
        if act == "trap":
            done = any(e["type"] == "trap_set" and e["unit"] == uid for e in self.events)
            return ("成就", "罠を仕掛け終えた") if done else ("途上", "罠を仕掛けている")
        if act in ("provoke", "fire", "decoy"):
            kinds = {"provoke": ("provoked", "相手が誘いに乗った", "相手は誘いに乗らなかった"), "fire": ("fire", "森に火を放った", "火は燃え広がらなかった"),
                     "decoy": ("decoy_set", "見せ旗を立て終えた", "見せ旗を支度している")}[act]
            done = any(e["type"] == kinds[0] and uid in (e["unit"], e.get("by")) for e in self.events)
            return ("成就", kinds[1]) if done else ("途上", kinds[2])
        if act == "retreat":
            return ("苦戦", "退く途中で追撃を受けた") if lost else ("成就", "無事に間合いを取った")
        return ("成就", f"攻撃に耐え、{lost}を失いながら踏みとどまった") if lost else ("成就", "その場を保った")

    def highlights(self):
        """報告の見どころ候補。同じ部隊の出来事ばかりにならないよう上位を選ぶ。"""
        picked, seen = [], set()
        for e in sorted(self.events, key=lambda e: -e["drama"]):
            who = {v for k in ("unit", "by", "saved", "target", "winner", "loser") if isinstance(v := e.get(k), str)}
            if who and who <= seen:
                continue
            picked.append(e["id"])
            seen |= who
            if len(picked) == 3:
                break
        return picked
