"""開戦前の布陣。軍師が、本陣のまわりの決まった範囲から、各隊の置き場所を選ぶ。

範囲は、本陣からのマス数と、地形を踏まえた行軍の時間の両方で決まる。街道沿いは遠くまで、森や坂の先は近くまで置ける。
"""
import copy
import heapq

from .board import DIRS, Board, dist


def zone(sc, cfg, side, arm):
    """その兵種を置けるマス {(x, y): 本陣からの行軍時間}。"""
    board, d, hq = Board(sc, cfg), cfg["deploy"], tuple(sc["armies"][side]["hq"])
    move, best, heap = cfg["arms"][arm]["move"], {hq: 0}, [(0, hq)]
    while heap:
        c, p = heapq.heappop(heap)
        if c > best[p]:
            continue
        for dx, dy in DIRS:
            q = (p[0] + dx, p[1] + dy)
            if board.inside(q) and (n := c + board.enter_cost(p, q, arm)) <= move * d["hours"] and n < best.get(q, n + 1):
                best[q] = n
                heapq.heappush(heap, (n, q))
    return {p: -(-c // move) for p, c in best.items() if dist(p, hq) <= d["radius"] and board.terrain(p) not in d["forbidden"]}


def place(sc, cfg, side, chosen):
    """選んだ場所に隊を置いた戦場と、不備の一覧を返す。置けない隊は元の場所に、ふさがっていれば近くの空きに置く。"""
    sc, bad, taken = copy.deepcopy(sc), [], {}
    units = {u["id"]: u for u in sc["armies"][side]["units"]}
    zones = {a: zone(sc, cfg, side, a) for a in {u["arm"] for u in units.values()}}
    chosen = chosen if isinstance(chosen, dict) else {}
    bad += [f"{i}: 自軍にいない隊" for i in chosen if i not in units]
    for i, u in units.items():
        p = chosen.get(i)
        if not (isinstance(p, (list, tuple)) and len(p) == 2 and all(type(x) is int for x in p)):
            bad.append(f"{i}: 置き場所がないか、[x, y] の形でない")
        elif tuple(p) not in zones[u["arm"]]:
            bad.append(f"{i}: ({p[0]},{p[1]}) は{cfg['arms'][u['arm']]['name']}を置ける範囲の外")
        elif tuple(p) in taken:
            bad.append(f"{i}: ({p[0]},{p[1]}) には {taken[tuple(p)]} がいる")
        else:
            taken[tuple(p)] = i
    for i, u in units.items():
        if i not in taken.values():
            p = min((q for q in zones[u["arm"]] if q not in taken), key=lambda q: (dist(q, u["pos"]), q))
            taken[p] = i
    for p, i in taken.items():
        units[i]["pos"] = list(p)
    return sc, bad


def area(sc, cfg, side):
    """範囲を示す地図の文。置けるマスだけ地形の字を出す。"""
    horse, foot = zone(sc, cfg, side, "cavalry"), zone(sc, cfg, side, "spear")
    xs = range(min(p[0] for p in horse), max(p[0] for p in horse) + 1)
    ys = range(min(p[1] for p in horse), max(p[1] for p in horse) + 1)

    def grid(cell):
        return "\n".join(["   y\\x " + " ".join(f"{x:2}" for x in xs)] + [f"{y:5}  " + " ".join(f"{cell((x, y)):>2}" for x in xs) for y in ys])
    return (f"地形（字は説明書の地図と同じ。× は置けない。* の付くマスは騎馬だけ置ける）\n```\n"
            + grid(lambda p: "×" if p not in horse and p not in foot else ("" if p in foot else "*") + sc["map"][p[1]][p[0]]) + "\n```\n"
            "標高\n```\n" + grid(lambda p: sc["height"][p[1]][p[0]] if p in horse or p in foot else "×") + "\n```")


def request(sc, cfg, side):
    """軍師に布陣を尋ねる文。"""
    return f"""# 開戦前の布陣

まず、全{len(sc['armies'][side]['units'])}隊の置き場所を決める。範囲は下の地図のとおり。敵も同じ広さの範囲から選ぶが、どこに置いたかは互いに分からない。
説明書の「開始」の場所は仮のもので、ここで選んだ場所から開戦する。

{area(sc, cfg, side)}

次の形のJSONだけを返すこと。
```json
{{"plan": "布陣の狙いを一文で（120字以内）", "why": "地形と開戦後の動きをどう考えたか（200字以内）", "place": {{"部隊ID": [x, y]}}}}
```"""
