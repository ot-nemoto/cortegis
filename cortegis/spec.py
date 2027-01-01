"""設定の数値から、合戦の決まりを文章に起こす。仕様書（docs/rules.md）と軍師用の説明書は、どちらもここから作る。

数値を文に直に書かない。設定を変えて tools/make_spec.py を動かせば、どの文書もそろって変わる。
"""

KIND = {"forest": "森", "hill": "丘か標高{hill}以上", "bridge": "橋", "hq": "本陣"}


def num(x):
    """余分な 0 を付けない数。"""
    return f"{x:.3f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def pct(x):
    return num(round(x * 100, 2)) + "%"


def signed(x):
    return ("+" if x > 0 else "−" if x < 0 else "") + num(abs(x))


def skill(u, cfg):
    """技の条件と効き目。"""
    s, f = u["skill"], cfg["field"]
    w, e, cap = s["when"], s["effect"], f.get("moved_cap", 99)
    when = []
    if "attackers_min" in w:
        when.append(f"{w['attackers_min']}隊以上に攻められた時")
    if "terrain" in w:
        when.append("・".join(KIND[t].format(hill=f["hill_height"]) for t in w["terrain"]) + "にいる時")
    if w.get("melee"):
        when.append("隣の敵を攻める時")
    if w.get("ranged"):
        when.append("離れて射る時")
    if "moved_min" in w:
        when.append(f"その時間に{min(cap, w['moved_min'])}マス以上動いた時")
    if "target_moved_min" in w:
        when.append(f"相手がその時間に{min(cap, w['target_moved_min'])}マス以上動いた時")
    if w.get("target_weak"):
        when.append("相手が壊走寸前か、兵が開戦時の55%以下の時")
    if w.get("outnumbered"):
        when.append("自分の兵が相手の9割より少ない時")
    if "ally_morale_max" in w:
        when.append(f"{w['ally_within']}マス以内の味方の士気が{w['ally_morale_max']}以下の時")
    if "ally_danger_within" in w:
        when.append(f"{w['ally_danger_within']}マス以内の危ない味方を助けに向かう時")
    if s["phase"] == "brink":
        when.append("壊走する時")
    does = []
    if "attack" in e:
        does.append(f"攻め×{num(e['attack'])}、相手の士気{signed(e['target_morale'])}")
    if "guard" in e:
        does.append(f"受ける損害÷{num(e['guard'])}、自分の士気{signed(e['self_morale'])}")
    if "ally_morale" in e:
        does.append(f"その味方の士気{signed(e['ally_morale'])}")
    if "set_morale" in e:
        does.append(f"壊走をまぬがれ、士気{e['set_morale']}に戻る")
    if "move" in e:
        does.append(f"行軍力{signed(f.get('skill_move', e['move']))}")
    both = "、かつ".join(x.removesuffix("時") if i < len(when) - 1 else x for i, x in enumerate(when))
    return f"{both}、{pct(s['chance'] * f.get('skill_rate', 1))}で{'、'.join(does)}"


def terrain_table(cfg, kinds):
    f, out = cfg["field"], ["| 場所 | 入る力 | 攻め | 守り | 隠れる |", "|---|---|---|---|---|"]
    for k in kinds:
        t = cfg["terrain"][k]
        cost = f"{t['cost']}（騎馬{t['cost'] + f['cavalry_forest']}）" if k == "forest" else t["cost"]
        horse = t.get("attack_by_arm", {}).get("cavalry")
        out.append(f"| {t['name']} | {cost} | ×{num(t['attack'])}{f'（騎馬×{num(horse)}）' if horse else ''} | ×{num(t['defense'])} | {str(t['conceal']) + 'マス' if t.get('conceal') else '—'} |")
    return "\n".join(out)


def rules(cfg, kinds=None):
    """合戦の決まりの全文（Markdown）。kinds は、その戦場にある地形。"""
    a, m, c, f, r, j = cfg["arms"], cfg["morale"], cfg["combat"], cfg["field"], cfg["rout"], cfg["judge"]
    cal, p, d, tr = f["calendar"], f["plots"], cfg["duel"], cfg["traits"]
    pv, dc, fi, rate = p["provoke"], p["decoy"], p["fire"], f["trait_rate"]
    kinds = kinds or [k for k in cfg["terrain"]]
    at, de = c["stance_attack"], c["stance_defense"]
    n, need, rest = j.get("nearest", 1), cfg.get("army_break_turns", 1), cfg["army_break"]
    names = {k: v["name"] for k, v in a.items()}
    match = "\n".join(f"| {names[x]} | " + " | ".join(f"×{num(cfg['matchup'][x][y])}" for y in a) + " |" for x in a)
    who = "いちばん近い一隊" if n == 1 else f"近い順に{n}隊の平均"
    council = cfg.get("council")
    stop = (f"前の命令から{council['respite']}時間たてば、敵の発見、奇襲、挑発、壊走などの大きな動きで、予定より早く止まる。本陣に踏み込まれた時、夜襲、総崩れの瀬戸際では、すぐに止まる"
            if council else "大きな動きがあれば予定より早く止まる")
    dep = cfg.get("deploy")
    camp = f"""## 開戦前の布陣
両軍の軍師が、開戦の前に自軍の各隊の置き場所を選ぶ。選べるのは、本陣から縦横の合計で{dep['radius']}マス以内で、しかも本陣から{dep['hours']}時間の行軍で着けるマス。だから街道沿いは遠くまで、森や坂の先は近くまで置ける。騎馬は槍や弓より広く置ける。
{'・'.join(cfg['terrain'][t]['name'] for t in dep['forbidden'])}には置けない。1マスに1隊。敵の布陣は、見えるまで分からない。

""" if dep else ""
    return f"""{camp}## 勝ち方
次の三つ。上から順に調べる。
1. **本陣制圧**: 戦える隊が、敵本陣のマスに{cfg['hq_hold_turns']}時間続けて居座る。踏み込んだ時、守る側の全隊の士気が{-m['hq_entered']}下がる。
2. **総崩れ**: 戦える敵を{rest}隊以下にし、{f'それが{need}時間続く。間に{rest + 1}隊まで立て直せば免れる。1隊も残らなければ、すぐに負け' if need > 1 else 'た時'}。壊走中の隊は、戦える隊に数えない。
3. **判定**: {cfg['max_turns']}時間で決着がつかなければ、残る兵の割合×{num(j['weight_troops'])} + 敵本陣への接近度×{num(j['weight_approach'])} を比べる。差が{num(j['draw_margin'] * 100)}ポイント未満なら引き分け。
   - 接近度は、両本陣の距離をどれだけ詰めたかの割合（敵本陣に着けば100%）。戦える隊のうち{who}で、終わりの時の位置だけを見る。{'' if n == 1 else f'戦える隊が{n}隊に足りなければ、足りない分は0%と数える。'}

## 動き
- 行軍力は1時間に{'、'.join(f"{v['name']}{v['move']}" for v in a.values())}。距離は縦横のマス数の合計で数える。入るのに要る力は、下の表の「入る力」に、登る標高1ごとに{f['climb_cost']}を足した数。足りない分は次の時間へ持ち越し、たまれば越える（合わせて{cal['march_cap']}まで）。
- 進んで敵の隣に入ると、そこで足が止まる。次の時間に離れることはできる。
- 味方のいるマスには止まれない。続けて{f['drill']['pass']}隊までなら、列のあいだを通り抜けて向こうの空いたマスへ出られる（通ったマスの分だけ力を使う）。怒って敵を追う隊は通り抜けられない。向かい合う味方どうしは入れ替われる。
- 両軍が同じ空きマスを取り合うと、行軍力の大きい兵種が、同じなら運のよい方が入る。
{"- `attack` と `support` で敵へ向かう槍と騎馬は、狙う敵に接している味方のマスを避け、空いた脇へ回る。大きく遠回りになる時は、味方の後ろで待つ。怒って追う隊は回り込まない。" + chr(10) if f['drill'].get('detour') else ''}- `move` と `retreat` は、ほかに道があれば、見えている敵の隣を避ける。見えない敵は避けられない。

## 地形
{terrain_table(cfg, kinds)}

「攻め」は攻める隊の足もと、「守り」は受ける隊の足もとの倍率で、損害は攻め÷守りになる。「隠れる」は、敵がそのマス数まで近づかないと見えないという意味。

## 損害
一時間の損害 = 攻める隊の兵 × {pct(c['damage_rate'])} × 次の倍率をすべて掛けた数。両軍の攻撃は同時に計算する。
- **武器**: 隣り合う戦いは槍×{num(a['spear']['melee'])}・騎馬×{num(a['cavalry']['melee'])}・弓×{num(a['bow']['melee'])}。弓が離れて射る時は×{num(a['bow']['ranged'])}。
- **相性**（行が攻める隊、列が受ける隊）

| | {' | '.join(names.values())} |
|---|---|---|---|
{match}

- **地形**: 上の表。
- **高低**: 標高差1ごとに{pct(f['height_attack'])}、最大{pct(f['height_attack_max'])}。高い側は強く、低い側は弱くなる。
- **士気**: {num(c['morale_base'])} + {num(c['morale_scale'])} × 士気÷100（士気100で×{num(c['morale_base'] + c['morale_scale'])}、25で×{num(round(c['morale_base'] + c['morale_scale'] / 4, 2))}）。
- **構え**（攻める側）: 攻撃・射撃・援護・伏兵×1、進軍×{num(at['move'])}、守備×{num(at['defend'])}、待機×{num(at['wait'])}、後退×{num(at['retreat'])}。
- **構え**（受ける側。この数で割る）: 守備{num(de['defend'])}、待機{num(de['wait'])}、進軍{num(de['move'])}、後退{num(de['retreat'])}、ほかは1。
- **囲み**: 前後から隣り合えば×{num(c['pincer_attack'])}、二方向なら×{num(c['side_attack'])}。離れた弓は数えない。
- **壊走した敵への攻め**: ×{num(c['vs_routed'])}（受ける側の構えは効かない）。
- **疲れ**: 疲れ100で×{num(1 - cal['tired_attack'])}。疲れに比例する。
- **夜**: 隣り合う戦い×{num(cal['night_attack'])}、離れた弓×{num(cal['night_shot'])}。
- **奇襲**×{num(f['ambush_attack'])}、**夜襲**×{num(cal['night_raid_attack'])}（条件は下の「隠れる・忍び寄る」）。
- **将**: 攻める将の武勇（弓が射る時は知略）と、受ける将の統率で、合わせて最大±{num(round(c['leader_effect'] * 200))}%ほど。
- **運**: ±{pct(c['random_spread'])}。

弓は{a['bow']['range']}マス先まで射てる（標高{f['hill_height']}以上なら{a['bow']['range'] + cfg['terrain']['hill']['range_bonus']}マス）。離れて射れば、槍と騎馬からは反撃されない。守備・待機の槍と騎馬は自分から攻めず、隣から攻められると応戦する。守備・待機の弓は、届く敵を自動で射る。計略や潜伏の最中の隊も、隣から攻められれば応戦する。

## 士気と壊走
- 兵を開戦時の1%失うごとに{signed(-m['per_loss_percent'])}。前後から挟まれると{signed(m['pincered'])}、二方向なら{signed(m['side_attacked'])}。与えた損害が受けた損害より多ければ{signed(m['outfighting'])}、少なければ{signed(m['outfought'])}。
- 孤立（{cfg['isolation_range']}マス以内に戦える味方がおらず、2マス以内に敵がいる）すると毎時{signed(m['isolated'])}。
- {m['near_range']}マス以内の味方が壊走すると{signed(m['ally_routed_near'])}、潰滅すると{signed(m['ally_destroyed'])}。敵を壊走・潰滅させると、攻めていた隊は{signed(m['enemy_routed_by_me'])}、ほかの隊は{signed(m['enemy_routed_army'])}。
- 戦わない時間は{signed(m['rest'])}（自軍の本陣の2マス以内なら{signed(m['rest'] + m['rest_near_hq'])}）。上がるのは、{m['cap_base']} + 60 × 残る兵の割合 まで。
- 士気{m['waver']}以下で壊走寸前。攻められている間は毎時{pct(m['waver_rout_chance'])}で壊走する。{m['steady']}まで戻れば持ち直す。{m['rout']}以下なら必ず壊走する。兵が開戦時の{pct(c['destroy_ratio'])}を切ると潰滅し、消える。
- 壊走した隊は行軍力{r['move']}で本陣へ逃げ、毎時、兵の{pct(r['straggler_loss'])}を失う。隣に敵がおらず、攻められてもいなければ、毎時{pct(r['rally_base'])} + 統率×{pct(r['rally_command'])}で立ち直る（本陣の2マス以内なら+{pct(r['rally_near_hq'])}、冷静な将は+{pct(r['rally_calm'])}）。立ち直ると士気{r['rally_morale']}。

## 疲れと回復
- 戦うと毎時+{cal['tire_fight']}、動くと+{cal['tire_march']}、夜に戦うか動けばさらに+{cal['tire_night']}、罠を張る間は+{cal['tire_march']}（上限100）。
- 動かず、戦わなければ毎時−{cal['rest']}。自軍の本陣か、自軍が押さえた村の{cal['shelter_range']}マス以内なら−{cal['rest_shelter']}で、散った兵も毎時{cal['return_per_turn']}戻る。
- 戻るのは、戦いで失った兵の{pct(cal['return_rate'])}まで（盤面の「戻せる兵」が残り）。罠と火で失った兵は戻らない。村は、戦える隊が入れば押さえたことになり、敵が入るまで変わらない。

## 目と夜
- 昼は{f['sight']}マス先まで見え、標高1ごとに{f['sight_per_height']}マス伸びる。本陣からも{f['hq_sight']}マス先まで見える。間の尾根が高ければ、向こうは見えない。
- 夜は{cal['night_from']}時から翌{cal['night_to'] - 1}時台まで。{cal['night_sight']}マスしか見えない。
- 森や村などの隊は、表の「隠れる」のマス数まで近づかないと見えない。伏兵と潜伏なら{f['ambush_conceal']}マスになる。隣の敵は必ず見える。

## 隠れる・忍び寄る
- **奇襲**: その時間の初めに敵から見えていない隊が、伏兵・攻撃・援護・射撃の命令で、見えている敵を攻めると、その一撃が×{num(f['ambush_attack'])}になり、相手の士気が{signed(f['ambush_morale'])}。伏兵の命令なら、{f['ambush_spring']}マス以内に来た敵へ自分から襲いかかる。隠れられる場所でなくても、夜や尾根の陰で見つかっていなければ成り立つ。
- **夜襲**: 夜、どちらも前の1時間に戦っておらず、攻める側が攻撃か進軍、受ける側が守備か待機なら、×{num(cal['night_raid_attack'])}になり、相手の士気が{signed(cal['night_raid_morale'])}。守備と待機以外の命令を出していれば受けない。一隊が一度に受ける夜襲は一つだけ。

## 計略
- **罠**: 同じマスに{f['trap_turns']}時間いて、その間に戦わなければ張れる。1隊{f['traps_per_unit']}つまで。敵が{f['trap_radius']}マス以内に入ると、兵の{pct(f['trap_loss'])}と士気{-f['trap_morale']}を失い、その時間は動けない。見破られる確率は知略×{pct(f['trap_spot'])}。働いた罠は消える。
- **挑発**: {pv['range']}マス以内の見えている敵。確率は{pct(pv['base'])} + 知略の差×{pct(pv['wit'])} + 性格（{'、'.join(f"{tr[k]['name']}{signed(round(v * 100))}" for k, v in pv['trait'].items())}ポイント）。効くと{pv['turns']}時間、相手は命令を聞かず、挑発した隊を追って攻める。使うと{pv['cool']}時間は使えない。
- **見せ旗**: 同じマスに{dc['turns']}時間いて、その間に戦わなければ立つ。1隊{dc['limit']}回まで、立てておけるのは一つ。敵の盤面には自分の隊として映り{'、士気も本物らしく動く' if dc.get('lively') else ''}。敵が{dc['expose']}マス以内に来るか、本物の姿も見られるとばれる。
- **火計**: 隣の森（弓は{fi['bow_range']}マス先まで）。成功率は{pct(fi['base'])} + 知略×{pct(fi['wit'])}。1隊{fi['limit']}回まで（失敗も数える）。{fi['burn']}時間燃え、隣の森へ毎時{pct(fi['spread'])}で燃え移る。中の隊は敵味方とも、毎時、兵の{pct(fi['loss'])}と士気{-fi['morale']}を失う。{'火がついた時に中にいた隊は、逃げる前に必ず一度は焼かれる。' if fi.get('sudden') else ''}火の中へは誰も踏み込まない。跡は隠れられない焼け跡になる。

罠と見せ旗は、本陣・橋・浅瀬・川には置けない。

## 将の性格・技・一騎打ち
- まれに命令に背く（毎時）。猛進: {tr['rush']['range']}マス以内に敵がいて守備・待機・進軍・後退なら{pct(tr['rush']['chance'] * rate)}で打ちかかる。慎重: 自分の{num(tr['caution']['odds'])}倍強い敵への攻撃を{pct(tr['caution']['chance'] * rate)}で取りやめて守る。義侠: {tr['chivalry']['range']}マス以内の危ない味方を{pct(tr['chivalry']['chance'] * rate)}で助けに行く。功名: {tr['glory']['range']}マス以内の壊走した敵を{pct(tr['glory']['chance'] * rate)}で追う。冷静な将は背かない。
- 技は、条件がそろうと一定の確率で出る。1隊につき1時間に1回まで。
- 隣り合って攻め合う両将の武勇がどちらも{d['min_valor']}以上なら、毎時{pct(d['chance'])}で一騎打ち。{pct(d['draw'])}は引き分け。勝つ見込みは武勇の3乗に比例する。勝者は士気{signed(d['winner_morale'])}、敗者は{signed(d['loser_morale'])}で、{pct(d['wound_chance'])}で手傷を負い、武勇・知略・統率が{d['wound_penalty']}低く扱われる。

## 命令
| action | target | 内容 |
|---|---|---|
| attack | 敵のID | 見えている敵を攻める。見失えば最後に見た所まで追う |
| move | [x,y] | 進む。隣に敵がいれば戦う |
| defend | なし | その場で守る |
| support | 味方のID | 付き従い、その味方に接する敵を攻める |
| retreat | [x,y]（省略時は本陣） | 自分からは攻めずに退く |
| wait | なし | 待つ。疲れのとれ方は守備と同じで、守りは守備より弱い |
| ambush | なし | 隠れられる場所で伏せ、{f['ambush_spring']}マス以内に来た敵を襲う |
| hide | なし | 隠れられる場所で息をひそめる。自分からは攻めず、見つからない限り射られない。敵をやり過ごす時に使う |
| shoot | 敵のID | 弓隊だけ。動かずに、狙った敵を射る。届かなければ届く別の敵を射る |
| trap | なし | 今いるマスに罠を張る |
| provoke | 敵のID | 敵将を挑発する |
| decoy | なし | 今いるマスに見せ旗を立てる |
| fire | [x,y] | 森に火を放つ |

壊走中の隊と、怒って敵を追う隊は、命令を聞かない。

## 命令を出す時
- 両軍がそれぞれ、次に命令を出すまでの時間（{council['respite'] if council else 1}〜8）を決め、短いほうだけ時が進む。{stop}。
"""


def book(cfg, scenarios, source="`config/rules_v1.json`"):
    """仕様書の全文。scenarios は [(戦場の名, 設定, 大きさ)]。"""
    fields = "\n".join(f"| {sc['name']} | {len(sc['map'][0])}×{len(sc['map'])} | {len(sc['armies']['west']['units'])}隊ずつ | {x['max_turns']}時間 | 朝{x['field']['calendar']['start_hour']}時 |" for sc, x in scenarios)
    skills, seen = [], set()
    for sc, x in scenarios:
        for side in sc["armies"].values():
            for u in side["units"]:
                if u["name"] not in seen:
                    seen.add(u["name"])
                    skills.append(f"| {u['name']} | {x['arms'][u['arm']]['name']} | {x['traits'][u['trait']]['name']} | {u['valor']}・{u['command']}・{u['wit']} | {u['skill']['name']}: {skill(u, x)} |")
    return f"""# 合戦の決まり（{cfg['rules']}）

この文書は {source} から `python3 tools/make_spec.py` で作っている。手で直さず、設定を直して作り直す。
1ターンは1時間、1マスは約1km。1隊は1000人。

| 戦場 | 広さ | 隊 | 長さ | 開戦 |
|---|---|---|---|---|
{fields}

長さは戦場ごとに違う。下の文の{cfg['max_turns']}時間は「八谷の戦い」のもの。

{rules(cfg)}
## 将の一覧
| 将 | 兵種 | 性格 | 武勇・統率・知略 | 技 |
|---|---|---|---|---|
{chr(10).join(skills)}
"""
