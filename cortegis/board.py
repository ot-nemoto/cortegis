"""地図と部隊の位置に関する小さな道具。状態はすべてJSONにできる辞書で持つ。"""
import heapq

SIDES = ("west", "east")
DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def foe(side):
    return "east" if side == "west" else "west"


def dist(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def pos(unit):
    return tuple(unit["pos"])


def active(unit):
    """命令を受けて戦える部隊か。"""
    return unit["state"] in ("normal", "wavering")


def clock(cfg, turn):
    """ターン番号を (何日目, 時, 夜か) にする。1ターンは1時間。昼夜のない戦場では (1, None, False)。"""
    c = cfg.get("field", {}).get("calendar")
    if not c:
        return 1, None, False
    total = c["start_hour"] + max(turn, 1) - 1
    hour = total % 24
    return total // 24 + 1, hour, hour >= c["night_from"] or hour < c["night_to"]


def merge(base, extra):
    """設定の上書き。extra にある項目だけを差し替えた新しい辞書を返す。"""
    out = dict(base)
    for k, v in extra.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def alive(unit):
    return unit["state"] != "destroyed"


class Board:
    def __init__(self, scenario, cfg):
        self.rows = scenario["map"]
        self.legend = scenario["legend"]
        self.cfg = cfg
        self.field = cfg.get("field", {})  # 広い戦場用の設定。ない戦場では標高も視界も働かない
        self.heights = scenario.get("height")
        self.night = False
        self.burnt, self.fires = set(), {}
        self.w, self.h = len(self.rows[0]), len(self.rows)
        self.rivers = any(self.legend[c] == "river" for r in self.rows for c in set(r))
        self.landmarks = {tuple(m["pos"]): m for m in scenario["landmarks"]}
        self.hq = {s: tuple(scenario["armies"][s]["hq"]) for s in SIDES}
        self.army_name = {s: scenario["armies"][s]["name"] for s in SIDES}

    def inside(self, p):
        return 0 <= p[0] < self.w and 0 <= p[1] < self.h

    def load(self, state):
        """状態から、時刻と、燃えている森・焼け跡を読み込む。"""
        self.fires = {tuple(f["pos"]): f for f in state.get("fires", [])}
        self.burnt = {tuple(p) for p in state.get("burnt", [])}
        return self

    def terrain(self, p):
        if self.burnt and tuple(p) in self.burnt:
            return "burnt"
        return self.legend[self.rows[p[1]][p[0]]]

    def tdata(self, p):
        return self.cfg["terrain"][self.terrain(p)]

    def cost(self, p):
        return self.tdata(p)["cost"]

    def set_turn(self, turn):
        """昼夜のある戦場で、そのターンの時刻を決める。"""
        self.day, self.hour, self.night = clock(self.cfg, turn)
        return self

    def height(self, p):
        return int(self.heights[p[1]][p[0]]) if self.heights else 0

    def ground(self, p):
        """スキルの条件などに使う地形の種類。高い場所は、草木に関係なく「丘」としても扱う。"""
        kinds = {self.terrain(p)}
        if self.heights and self.height(p) >= self.field["hill_height"]:
            kinds.add("hill")
        return kinds

    def enter_cost(self, a, b, arm=None):
        c = self.cost(b)
        if arm == "cavalry" and self.terrain(b) == "forest":
            c += self.field.get("cavalry_forest", 1)
        return c + max(0, self.height(b) - self.height(a)) * self.field.get("climb_cost", 0)

    def can_see(self, a, target, reach=None):
        """a にいる部隊から target が見えるか。遠すぎる、身を隠している、間の高みに遮られると見えない。"""
        f, b = self.field, pos(target)
        d = dist(a, b)
        if d <= 1:
            return True
        far = reach or f["sight"] + f["sight_per_height"] * self.height(a)
        if self.night:
            far = min(far, f["calendar"]["night_sight"])
        hide = self.tdata(b).get("conceal") if b not in self.fires else None  # 火に包まれた森には隠れられない
        if hide:
            far = min(far, f["ambush_conceal"] if target.get("lurking") else hide)
        if d > far:
            return False
        ha, hb, n = self.height(a), self.height(b), max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        for k in range(1, n):
            q = (round(a[0] + (b[0] - a[0]) * k / n), round(a[1] + (b[1] - a[1]) * k / n))
            if self.height(q) > ha + (hb - ha) * k / n + 0.9:
                return False
        return True

    def visible(self, units, side):
        """side の軍に見えている敵の部隊ID。視界の仕組みがない戦場では全部見える。"""
        foes = [u for u in units.values() if u["side"] != side and alive(u)]
        if not self.field:
            return {u["id"] for u in foes}
        eyes = [pos(u) for u in units.values() if u["side"] == side and alive(u)]
        return {u["id"] for u in foes if any(self.can_see(p, u) for p in eyes)
                or self.can_see(self.hq[side], u, self.field["hq_sight"])}

    def phantoms(self, units, state, side):
        """side の軍が本物と思い込んでいる「見せ旗」。{仕掛けた部隊のID: 見せ旗}。本物の姿が見えていれば騙されない。"""
        if not state.get("decoys"):
            return {}
        real = self.visible(units, side)
        eyes = [pos(u) for u in units.values() if u["side"] == side and alive(u)]
        return {d["by"]: d for d in state["decoys"] if d["side"] != side and d["by"] not in real and alive(units[d["by"]])
                and any(self.can_see(p, {"pos": d["pos"]}) for p in eyes)}

    def beside(self, spots):
        """敵のいるマスの隣。進軍と後退は、できるだけここを通らない。"""
        return {(x + dx, y + dy) for x, y in spots for dx, dy in DIRS}

    def place(self, p):
        """報告に使う地名。"""
        p = tuple(p)
        if p in self.landmarks:
            return self.landmarks[p]["name"]
        for s in SIDES:
            if p == self.hq[s]:
                return self.army_name[s] + "本陣"
        t = self.tdata(p)["name"]
        near = min(self.landmarks, key=lambda q: (dist(p, q), q))
        for s in SIDES:
            if dist(p, self.hq[s]) <= 2:
                return f"{self.army_name[s]}本陣近くの{t}"
        if dist(p, near) <= self.field.get("near_place", 2):
            return f"{self.landmarks[near]['name']}近くの{t}"
        if not self.rivers:
            return f"{'西' if p[0] * 2 < self.w - 1 else '東' if p[0] * 2 > self.w - 1 else '中央'}{'' if p[0] * 2 == self.w - 1 else '側'}の{t}"
        bank = "川中" if t == "川" else ("西岸" if self._west_bank(p) else "東岸")
        return f"{bank}の{t}"

    def _west_bank(self, p):
        return not any(self.terrain((x, p[1])) in ("river", "bridge", "ford") for x in range(0, p[0]))

    def next_step(self, start, goal, blocked, slow, flip=False, arm=None, wary=(), held=(), detour=0):
        """start から goal への最短路の次の一歩。goal 自体は塞がっていても目指せる。

        wary は敵のそばのマス。ほかに道があれば避ける。
        held は味方が敵と組み合っていて空かないマス。detour の重さをかけて、脇へ回る道を選ばせる。
        flip は同点時の選び方を点対称にするためのもの（東軍で True）。
        """
        if start == goal:
            return None
        fear = self.field.get("drill", {}).get("avoid", 0)
        best = {goal: 0}
        heap = [(dist(start, goal), 0, goal)]  # 1マスの重さは1以上なので、残りの距離を見込みに使える
        limit = None
        while heap:  # ゴール側から探索し、start に隣り合う最良のマスを選ぶ
            f, d, p = heapq.heappop(heap)
            if limit is not None and f > limit:
                break
            if d > best[p]:
                continue
            if p == start:
                limit = f  # 同じ重さの道をすべて調べ終えてから止める（選び方を東西で対称にするため）
                continue
            crowd = self.field.get("slow_cost", 3) if p in slow else 0
            crowd += (fear if p in wary else 0) + (detour if p in held else 0)
            for dx, dy in DIRS:
                q = (p[0] + dx, p[1] + dy)
                if not self.inside(q) or (q in blocked and q != start):
                    continue
                enter = d + crowd + (self.enter_cost(q, p, arm) if self.heights else self.cost(p))
                if enter < best.get(q, 1e9):
                    best[q] = enter
                    heapq.heappush(heap, (enter + abs(q[0] - start[0]) + abs(q[1] - start[1]), enter, q))
        if start not in best:
            return None
        options = []
        for dx, dy in DIRS:
            q = (start[0] + dx, start[1] + dy)
            if q in best and (q == goal or q not in blocked):
                tie = (-q[0], -q[1]) if flip else q
                options.append((best[q] + (self.enter_cost(start, q, arm) if self.heights else self.cost(q))
                                + (self.field.get("slow_cost", 3) if q in slow else 0) + (fear if q in wary else 0) + (detour if q in held else 0), dist(q, goal), tie, q))
        return min(options)[3] if options else None
