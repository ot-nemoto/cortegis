"""標高から地形を作る: python3 tools/make_map.py [種]

山、谷、川、道のつながりを自然に見せつつ、全体を180度の点対称にして両軍の条件をそろえる。
結果は config/scenario_oborodani.json の map と height に書き込む（部隊と地名は手で書く）。
"""
import heapq
import json
import math
import random
import sys
from pathlib import Path

W, H = 31, 19
CX, CY = (W - 1) / 2, (H - 1) / 2
HQ, FORD, BRIDGE, VILLAGE = (3, 12), 3, (15, 9), (8, 11)


def noise(seed, scale):
    """格子点の乱数をなめらかにつないだ起伏。"""
    r = random.Random(seed)
    g = {}

    def v(i, j):
        return g.setdefault((i, j), r.random())
    for i in range(-2, 40):
        for j in range(-2, 40):
            v(i, j)

    def f(x, y):
        x, y = x / scale, y / scale
        i, j = math.floor(x), math.floor(y)
        s, t = ((k * k * (3 - 2 * k)) for k in (x - i, y - j))
        return (v(i, j) * (1 - s) + v(i + 1, j) * s) * (1 - t) + (v(i, j + 1) * (1 - s) + v(i + 1, j + 1) * s) * t
    return f


def mirror(p):
    return W - 1 - p[0], H - 1 - p[1]


def river_x(y):
    d = y - CY
    return CX + 2.6 * math.sin(d * 0.55) + 0.12 * d


def make(seed):
    a, b, c = noise(f"{seed}a", 5), noise(f"{seed}b", 2.2), noise(f"{seed}c", 3)

    def sym(f, x, y):
        m = mirror((x, y))
        return (f(x, y) + f(*m)) / 2

    def bump(x, y, px, py, r, h):
        return h * math.exp(-((x - px) ** 2 + ((y - py) * 1.1) ** 2) / r ** 2)

    def high(x, y):
        h = 2.6 * sym(a, x, y) + 1.1 * sym(b, x, y) - 1.1
        for px, py, r, s in ((8, 5, 3.0, 2.6), (10, 14.5, 2.4, 2.2), (1, 1, 5, 2.5), (6, 18.5, 4, 2.2)):
            h += bump(x, y, px, py, r, s) + bump(x, y, *mirror((px, py)), r, s)
        near = abs(x - river_x(y))
        h *= min(1, near / 4) ** 0.8
        for q in (HQ, mirror(HQ), VILLAGE, mirror(VILLAGE)):
            d = math.dist((x, y), q)
            h = h if d > 3 else h * (0.35 + 0.65 * d / 3)
        return max(0, h)
    height = {(x, y): min(4, int(high(x, y) + 0.35)) for x in range(W) for y in range(H)}
    river = {(int(river_x(k / 40) + 0.5), int(k / 40 + 0.5)) for k in range(0, (H - 1) * 40 + 1)}
    river |= {mirror(p) for p in river}
    cell = {}
    for p in height:
        w = (sym(c, *p) + sym(b, p[0] + 0.5, p[1] + 0.5)) / 2
        near = abs(p[0] - river_x(p[1]))
        if height[p] >= 4:
            cell[p] = "M"
        elif w > 0.52 and height[p] >= 1:
            cell[p] = "F"
        elif height[p] == 0 and near < 4 and w < 0.42:
            cell[p] = "S"
        else:
            cell[p] = "."
    for p in height:  # 森や湿地も、西半分を回転させて東半分に写す
        if (p[0], p[1]) > (BRIDGE[0], BRIDGE[1]):
            cell[p] = cell[mirror(p)]
    for p in river:
        cell[p], height[p] = "R", 0
    for p in list(river):
        if p[1] in (FORD, H - 1 - FORD):
            cell[p] = "D"
    cell[BRIDGE] = "B"
    ford = min(p for p in river if p[1] == FORD)

    def road(start, goal):
        cost = {"M": 60, "F": 5, "S": 6, ".": 3, "R": 200, "D": 3, "B": 1, "=": 1, "V": 1}
        best, heap, prev = {start: 0}, [(0, start)], {}
        while heap:
            d, p = heapq.heappop(heap)
            if p == goal:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q = (p[0] + dx, p[1] + dy)
                if q in cell:
                    e = d + cost[cell[q]] + 5 * abs(height[q] - height[p])
                    if e < best.get(q, 1e9):
                        best[q], prev[q] = e, p
                        heapq.heappush(heap, (e, q))
        p = goal
        while p != start:
            p = prev[p]
            if p != start and cell[p] in ".FSM":
                for q in (p, mirror(p)):
                    cell[q] = "="
    road(HQ, VILLAGE)
    road(VILLAGE, (BRIDGE[0], BRIDGE[1]))
    road(HQ, ford)
    for q in (VILLAGE, mirror(VILLAGE)):
        cell[q] = "V"
        n = (q[0], q[1] + (1 if q == VILLAGE else -1))
        cell[n] = "V"
    cell[HQ], cell[mirror(HQ)] = "W", "E"
    rows = ["".join(cell[x, y] for x in range(W)) for y in range(H)]
    return rows, ["".join(str(height[x, y]) for x in range(W)) for y in range(H)]


if __name__ == "__main__":
    rows, height = make(sys.argv[1] if len(sys.argv) > 1 else "1")
    path = Path(__file__).resolve().parent.parent / "config/scenario_oborodani.json"
    if "--write" in sys.argv:
        s = json.loads(path.read_text("utf-8"))
        s["map"], s["height"] = rows, height
        path.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for r, h in zip(rows, height):
        print(r, h)
