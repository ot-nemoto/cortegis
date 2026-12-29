"""八谷の地形を作る: python3 tools/make_wide_map.py [種] [--write]

山なみで三筋の道を隔て、川の渡り場を五つ置く。全体は180度の点対称。
--write で config/scenario_yatsudani.json の map と height に書き込む（部隊と地名は手で書く）。
"""
import heapq
import json
import math
import sys
from pathlib import Path

from make_map import noise

W, H = 61, 37
CX, CY = (W - 1) / 2, (H - 1) / 2
HQ, NORTH, MID, SOUTH = (5, 24), (13, 9), (14, 21), (12, 31)  # 西軍の本陣と三つの村
FORDS, BRIDGE = (4, 11, 25, 32), (30, 18)
PEAKS = [(21, 15.5, 3.4, 3.6), (18, 26.5, 3.4, 3.4), (7, 16, 3.2, 3.0), (21, 6.5, 2.8, 2.8), (2, 3, 5, 3.0), (3, 35, 4, 2.4), (24, 29.5, 2.4, 2.6), (13, 15, 2.4, 2.0)]


def mirror(p):
    return W - 1 - p[0], H - 1 - p[1]


def river_x(y):
    d = y - CY
    return CX + 7 * math.sin(d * 0.36) * min(1, abs(d) / 9)


def make(seed):
    a, b, c = noise(f"{seed}a", 6), noise(f"{seed}b", 2.4), noise(f"{seed}c", 3.4)

    def sym(f, x, y):
        m = mirror((x, y))
        return (f(x / 2 + 3, y / 1.2) + f(m[0] / 2 + 3, m[1] / 1.2)) / 2

    def high(x, y):
        h = 2.2 * sym(a, x, y) + 1.0 * sym(b, x, y) - 1.1
        for px, py, r, s in PEAKS:
            for qx, qy in ((px, py), mirror((px, py))):
                h += s * math.exp(-((x - qx) ** 2 + ((y - qy) * 1.1) ** 2) / r ** 2)
        h *= min(1, abs(x - river_x(y)) / 4) ** 0.8
        for q in (HQ, NORTH, MID, SOUTH):
            for t in (q, mirror(q)):
                d = math.dist((x, y), t)
                h = h if d > 3 else h * (0.3 + 0.7 * d / 3)
        return max(0, h)
    height = {(x, y): min(4, int(high(x, y) + 0.35)) for x in range(W) for y in range(H)}
    river = {(int(river_x(k / 60) + 0.5), int(k / 60 + 0.5)) for k in range(0, (H - 1) * 60 + 1)}
    river |= {mirror(p) for p in river}
    cell = {}
    for p in height:
        w = (sym(c, *p) + sym(b, p[0] + 0.5, p[1] + 0.5)) / 2
        near = abs(p[0] - river_x(p[1]))
        cell[p] = ("M" if height[p] >= 4 else "F" if w > (0.49 if height[p] else 0.56)
                   else "S" if height[p] == 0 and near < 4 and w < 0.4 else ".")
    for p in height:
        if (p[1], p[0]) > (CY, CX):
            cell[p], height[p] = cell[mirror(p)], height[mirror(p)]
    for p in river:
        cell[p], height[p] = "D" if p[1] in FORDS else "R", 0
    cell[BRIDGE] = "B"

    def road(start, goal):
        cost = {"M": 90, "F": 5, "S": 6, ".": 3, "R": 400, "D": 60, "B": 1, "=": 1, "V": 1, "W": 1}
        best, heap, prev = {start: 0}, [(0, start)], {}
        while heap:
            d, p = heapq.heappop(heap)
            if p == goal:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q = (p[0] + dx, p[1] + dy)
                if q in cell:
                    e = d + cost[cell[q]] + 6 * abs(height[q] - height[p])
                    if e < best.get(q, 1e9):
                        best[q], prev[q] = e, p
                        heapq.heappush(heap, (e, q))
        p = goal
        while p != start:
            p = prev[p]
            if p != start and cell[p] in ".FSM":
                for q in (p, mirror(p)):
                    cell[q] = "="

    def west_bank(y):
        return min(p for p in river if p[1] == y)
    road(HQ, MID)
    road(MID, BRIDGE)
    road(HQ, NORTH)
    road(HQ, SOUTH)
    road(NORTH, west_bank(11))
    road(SOUTH, west_bank(25))
    for q in (NORTH, MID, SOUTH):
        for r in (q, (q[0], q[1] + 1)):
            cell[r], cell[mirror(r)] = "V", "V"
    cell[HQ], cell[mirror(HQ)] = "W", "E"
    return ["".join(cell[x, y] for x in range(W)) for y in range(H)], ["".join(str(height[x, y]) for x in range(W)) for y in range(H)]


if __name__ == "__main__":
    rows, height = make(sys.argv[1] if len(sys.argv) > 1 else "1")
    path = Path(__file__).resolve().parent.parent / "config/scenario_yatsudani.json"
    if "--write" in sys.argv:
        s = json.loads(path.read_text("utf-8"))
        s["map"], s["height"] = rows, height
        path.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for y, r in enumerate(rows):
        print(f"{y:2d} {r}")
    print({k: sum(r.count(k) for r in rows) for k in "MFRDBS=V."}, "点対称", [r[::-1].translate(str.maketrans("WE", "EW")) for r in rows[::-1]] == rows, [r[::-1] for r in height[::-1]] == height)
