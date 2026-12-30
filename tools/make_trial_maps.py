"""軍師の腕試しに使う小さな戦場を三つ作る: python3 tools/make_trial_maps.py [--write]

どれも31×19マスで、180度の点対称。24時間で決着が見えるよう、両軍を初めから近くに置く。
  sewatari 川と橋（渡れる所が少ない） / miyama 森と山（見通しが悪く高低差がある） / hirono 平原と村（開けている）
"""
import json
import math
import sys
from pathlib import Path

from make_map import noise

ROOT = Path(__file__).resolve().parent.parent
W, H = 31, 19
CX, CY = 15, 9
HQ = (3, 11)
START = [(6, 9), (7, 11), (5, 12), (7, 10), (6, 8), (5, 10), (6, 11), (7, 9), (6, 12), (5, 11)]  # 部隊の並び順。騎馬は脇、槍は前、弓は後ろ


def mirror(p):
    return W - 1 - p[0], H - 1 - p[1]


def line(a, b):
    """縦横に一歩ずつ進む、まっすぐに近い道。"""
    (x, y), out = a, [a]
    while (x, y) != b:
        if abs(b[0] - x) * abs(b[1] - a[1]) >= abs(b[1] - y) * abs(b[0] - a[0]) and x != b[0] or y == b[1]:
            x += 1 if b[0] > x else -1
        else:
            y += 1 if b[1] > y else -1
        out.append((x, y))
    return out


def make(name):
    wood, hill = noise(f"{name}-wood", 2.6), noise(f"{name}-hill", 3.0)
    sym = lambda f, p: (f(p[0] / 1.6 + 2, p[1] / 1.6 + 2) + f(mirror(p)[0] / 1.6 + 2, mirror(p)[1] / 1.6 + 2)) / 2
    cells = [(x, y) for y in range(H) for x in range(W)]
    half = [p for p in cells if (p[1], p[0]) <= (CY, CX)]

    def rank(f):  # 対になるマスは同じ順位にそろえる
        order = {p: i / len(half) for i, p in enumerate(sorted(half, key=lambda p: (-sym(f, p), p)))}
        return {p: order.get(p, order.get(mirror(p))) for p in cells}
    trees, highs = rank(wood), rank(hill)  # 0 が最も濃い。割合で切るので、森や山の広さを決められる
    want = {"sewatari": 0.22, "miyama": 0.42, "hirono": 0.07}[name]
    cell, height = {}, {}
    for p in cells:
        top = {"sewatari": (0.05, 0.12), "miyama": (0.05, 0.12, 0.22, 0.38), "hirono": (0.04, 0.10)}[name]
        height[p] = sum(highs[p] < t for t in top)
        cell[p] = "M" if height[p] >= 4 else "F" if trees[p] < want else "."
    near = lambda p, q, r: math.dist(p, q) <= r
    for p in cells:  # 陣のまわりは開けた平地
        if near(p, HQ, 2) or near(mirror(p), HQ, 2) or p in START or mirror(p) in START:
            cell[p], height[p] = ".", 0
    roads, villages = [], []
    if name == "sewatari":
        river = {(int(CX + 3 * math.sin((k / 40 - CY) * 0.42) * min(1, abs(k / 40 - CY) / 4) + 0.5), int(k / 40 + 0.5)) for k in range(0, (H - 1) * 40 + 1)}
        river |= {mirror(p) for p in river}
        for p in river:
            for q in ((p[0] + dx, p[1]) for dx in (-1, 0, 1)):
                height[q] = 0
            cell[p] = "D" if p[1] in (3, 15) else "R"
        bank = min(p[0] for p in river if p[1] == 3) - 1
        low = min(p[0] for p in river if p[1] == 15) - 1
        villages = [(9, 4), (9, 14)]
        roads = [line(HQ, (3, 9)) + line((3, 9), (CX, CY)), line((8, 9), (8, 4)) + line((8, 4), (bank, 3)), line((8, 9), (8, 14)) + line((8, 14), (low, 15))]
        marks = [("center_bridge", "中の橋", "crossing", (CX, CY)), ("north_bridge", "上の瀬", "crossing", (bank + 1, 3)), ("south_bridge", "下の瀬", "crossing", mirror((bank + 1, 3)))]
        names = ("上里村", "下里村", "下浜村", "上浜村")
    elif name == "miyama":
        villages = [(9, 14)]
        roads = [line(HQ, (3, 9)) + line((3, 9), (CX, CY)), line((6, 9), (6, 14)) + line((6, 14), (CX, 15))]
        marks = [("center_bridge", "峠の辻", "crossing", (CX, CY)), ("north_bridge", "北の切通し", "crossing", mirror((CX, 15))), ("south_bridge", "南の切通し", "crossing", (CX, 15))]
        names = ("里山村", "奥山村")
    else:
        villages = [(9, 4), (10, 13), (CX, CY)]
        roads = [line(HQ, (3, 9)) + line((3, 9), (CX, CY)), line((8, 9), (8, 4)) + line((8, 4), (CX, 4)), line((10, 9), (10, 14)) + line((10, 14), (CX, 14))]
        marks = [("center_bridge", "中野村", "village", (CX, CY)), ("north_bridge", "北の追分", "crossing", (CX, 4)), ("south_bridge", "南の追分", "crossing", (CX, 14))]
        names = ("北里村", "南里村", "南浜村", "北浜村")
    for road in roads:
        for p in road:
            for q in (p, mirror(p)):
                if cell[q] == "R":
                    cell[q] = "B"
                elif cell[q] in ".FM":
                    cell[q] = "="
                    height[q] = min(height[q], 2)
    for v in villages:
        for q in (v, mirror(v)):
            cell[q], height[q] = "V", min(height[q], 1)
    cell[HQ], cell[mirror(HQ)] = "W", "E"
    height[HQ] = height[mirror(HQ)] = 0
    ends = [v for v in villages if v != (CX, CY)]
    label = [n for n in names if n]
    marks += [(f"w_village{i}", label[i], "village", v) for i, v in enumerate(ends)]
    marks += [(f"e_village{i}", label[len(ends) + i], "village", mirror(v)) for i, v in enumerate(ends)]
    for kind, sign, title in (("hill", highs, ("西の岳", "東の岳")), ("forest", trees, ("西の森", "東の森"))):
        fit = [p for p in cells if p[0] < CX - 1 and (cell[p] == "F" if kind == "forest" else height[p] >= 1) and all(math.dist(p, m[3]) > 2 for m in marks)]
        if fit:
            p = min(fit, key=lambda p: (sign[p], p))
            marks += [(f"w_{kind}", title[0], kind, p), (f"e_{kind}", title[1], kind, mirror(p))]
    return (["".join(cell[x, y] for x in range(W)) for y in range(H)], ["".join(str(height[x, y]) for x in range(W)) for y in range(H)],
            [{"id": i, "name": n, "kind": k, "pos": list(p)} for i, n, k, p in marks])


TITLE = {"sewatari": ("瀬渡りの戦い", "川が野を二つに割る。渡れるのは、中の橋と二つの浅瀬だけ。"), "miyama": ("深山の戦い", "森と山が目をさえぎる。道は峠の辻と、南北の切通し。"),
         "hirono": ("広野の戦い", "見晴らしのよい平原に、村が点々とある。")}


def main():
    base = json.loads((ROOT / "config/scenario_yatsudani.json").read_text("utf-8"))
    for name, (title, text) in TITLE.items():
        rows, high, marks = make(name)
        assert [r[::-1].translate(str.maketrans("WE", "EW")) for r in rows[::-1]] == rows and [r[::-1] for r in high[::-1]] == high, name
        sc = {"id": f"trial_{name}", "name": title, "place": title[:2], "description": text + "24時間の腕試し。地形は180度の点対称。",
              "legend": base["legend"], "landmarks": marks, "map": rows, "height": high,
              "balance": ["balance_wide.json", "balance_week.json", "balance_grand.json", "balance_duel.json", "balance_trial.json"], "armies": json.loads(json.dumps(base["armies"]))}
        for s in ("west", "east"):
            a = sc["armies"][s]
            a["hq"] = list(HQ if s == "west" else mirror(HQ))
            spots = dict(zip(("cavalry", "spear", "bow"), ([(6, 8), (6, 12), (7, 8)], [(7, 9), (7, 10), (7, 11), (7, 12)], [(6, 9), (6, 10), (6, 11)])))
            for arm, places in spots.items():
                us = [u for u in a["units"] if u["arm"] == arm]
                assert len(us) == len(places), (arm, len(us))
                for u, p in zip(us, places):
                    u["pos"] = list(p if s == "west" else mirror(p))
        print(title, *(f"{y:2} {r}  {h}" for y, (r, h) in enumerate(zip(rows, high))), " ".join(f"{m['name']}{tuple(m['pos'])}" for m in marks), sep="\n")
        if "--write" in sys.argv:
            (ROOT / f"config/scenario_trial_{name}.json").write_text(json.dumps(sc, ensure_ascii=False, indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main()
