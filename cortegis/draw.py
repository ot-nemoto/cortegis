"""文字だけの戦況図。1マスを全角2文字で描き、どの環境でも桁がずれにくくする。"""
from .board import SIDES

MARK = {"plain": "　・", "forest": "　森", "hill": "　丘", "river": "～～", "bridge": "＝＝",
        "mountain": "　山", "ford": "～瀬", "marsh": "　沼", "road": "　－", "village": "　村"}
LEGEND = "白＝白嶺軍　朱＝朱浜軍（続く1字は部隊長の姓）　走＝壊走中　・平地　森　丘　～～川　＝＝橋　本陣"


def draw_map(scenario, units, now):
    at = {tuple(a["pos"]): i for i, a in now.items() if a["state"] != "destroyed"}
    lines = []
    for y, row in enumerate(scenario["map"]):
        cells = []
        for x, ch in enumerate(row):
            if (x, y) in at:
                i = at[(x, y)]
                mark = "走" if now[i]["state"] == "routed" else scenario["armies"][units[i]["side"]]["mark"]
                cells.append(mark + units[i]["glyph"])
            else:
                t = scenario["legend"][ch]
                cells.append("本陣" if t == "hq" else MARK[t])
        lines.append("".join(cells))
    return "\n".join(lines)


def roster(scenario, units, now):
    """両軍の兵力と士気を1行ずつ。"""
    tag = {"normal": "", "wavering": "・壊走寸前", "routed": "・壊走中"}
    out = []
    for s in SIDES:
        parts = []
        for i, u in units.items():
            if u["side"] == s:
                a = now[i]
                parts.append(f"{u['name']} 潰滅" if a["state"] == "destroyed" else f"{u['name']} {a['troops']}（士気{a['morale']:.0f}{tag[a['state']]}）")
        out.append(f"- **{scenario['armies'][s]['name']}** 計{sum(now[i]['troops'] for i, u in units.items() if u['side'] == s)}: " + "、".join(parts))
    return "\n".join(out)
