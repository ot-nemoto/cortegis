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


def alive(unit):
    return unit["state"] != "destroyed"


class Board:
    def __init__(self, scenario, cfg):
        self.rows = scenario["map"]
        self.legend = scenario["legend"]
        self.cfg = cfg
        self.w, self.h = len(self.rows[0]), len(self.rows)
        self.landmarks = {tuple(m["pos"]): m for m in scenario["landmarks"]}
        self.hq = {s: tuple(scenario["armies"][s]["hq"]) for s in SIDES}
        self.army_name = {s: scenario["armies"][s]["name"] for s in SIDES}

    def inside(self, p):
        return 0 <= p[0] < self.w and 0 <= p[1] < self.h

    def terrain(self, p):
        return self.legend[self.rows[p[1]][p[0]]]

    def tdata(self, p):
        return self.cfg["terrain"][self.terrain(p)]

    def cost(self, p):
        return self.tdata(p)["cost"]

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
        if dist(p, near) <= 2:
            return f"{self.landmarks[near]['name']}近くの{t}"
        bank = "川中" if t == "川" else ("西岸" if self._west_bank(p) else "東岸")
        return f"{bank}の{t}"

    def _west_bank(self, p):
        return not any(self.terrain((x, p[1])) in ("river", "bridge") for x in range(0, p[0]))

    def next_step(self, start, goal, blocked, slow, flip=False):
        """start から goal への最短路の次の一歩。goal 自体は塞がっていても目指せる。

        flip は同点時の選び方を点対称にするためのもの（東軍で True）。
        """
        if start == goal:
            return None
        best = {goal: 0}
        heap = [(0, goal)]
        while heap:  # ゴール側から探索し、start に隣り合う最良のマスを選ぶ
            d, p = heapq.heappop(heap)
            if d > best[p]:
                continue
            if p == start:
                break
            enter = self.cost(p) + (3 if p in slow else 0)
            for dx, dy in DIRS:
                q = (p[0] + dx, p[1] + dy)
                if not self.inside(q) or (q in blocked and q != start):
                    continue
                if d + enter < best.get(q, 1e9):
                    best[q] = d + enter
                    heapq.heappush(heap, (d + enter, q))
        if start not in best:
            return None
        options = []
        for dx, dy in DIRS:
            q = (start[0] + dx, start[1] + dy)
            if q in best and (q == goal or q not in blocked):
                tie = (-q[0], -q[1]) if flip else q
                options.append((best[q] + self.cost(q) + (3 if q in slow else 0), dist(q, goal), tie, q))
        return min(options)[3] if options else None
