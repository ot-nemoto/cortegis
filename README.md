# cortegis — AI同士の合戦シミュレーション（試作）

二人の軍師が命令だけを出し、移動、戦闘、士気、勝敗はエンジンが計算する合戦です。Pythonの標準ライブラリだけで動き、追加の部品は要りません（3.13で動作確認）。

## まず読むもの

- **[戦況報告](battles/seed-58/report.md)** — 代表の1合戦。全17ターンを戦況図つきで通して読めます
- [100合戦の集計](results/batch-100/summary.md)、[何が勝敗を決めるか](results/sensitivity.md)
- [面白さとバランスの課題](docs/findings.md)

## 合戦の決まり（ルール第1版）

[合戦の決まり](docs/rules.md)に、勝ち方、損害の式、士気、計略、命令をすべて数字つきでまとめてある。今後の対戦はこの版で行う。

- 数値の元は `config/rules_v1.json` ひとつ。仕様書、軍師用の説明書、作戦の手引き（`mockups/tactics.html`）は、どれもここから作る。
- 数値を変えたら `python3 tools/make_spec.py` で作り直す。食い違いや書きもらしがあれば、テストが止める。手引きの文を直す時は `mockups/tactics.src.html` を直す。
- **第1版は凍結した。** 数値もエンジンの動きも変えない。変える時は `rules_v2.json` を作り、版を上げる。うっかり変えると、テスト（`tests/test_rules.py`）が止める。保存済みの合戦は、その時の設定ごと残してあるので再現できる。

それまでの決まりから変えたこと:

| 決まり | 前 | 第1版 |
|---|---|---|
| 総崩れ | 戦える隊が2隊以下ですぐに | 4隊以下が3時間続いた時（間に立て直せば免れる） |
| 本陣制圧 | 4時間 | 3時間 |
| 判定の接近度 | いちばん近い一隊 | 近い3隊の平均 |
| 損害の出発点 | 兵の12% | 兵の15% |
| 見せ旗の士気 | いつも72 | 立てた隊の士気から、本物らしく動く |
| 火計 | 成功率は35%から。火がついても、中の隊は焼かれる前に逃げられた | 50%から。中にいた隊は必ず一度焼かれる |
| 命令の間 | 1時間から選べ、大きな動きのたびに止まる | 2時間から選ぶ。急ぎの時を除き、2時間は止まらない |

確かめたこと: 仮の軍師どうしの短い戦（3戦場、各40戦）では、時間切れの判定が120戦中26戦から10戦に減った。AIの軍師は慎重で、試しの1戦（`trials/rules-v1-check`、命令の間を2時間にする前）は36時間でも判定になった。そこで、小さな戦場の長さを60時間に延ばした。延ばしたあとの2戦（`trials/rules-v1-check` の `-60h`）は、深山が58時間目の総崩れ、瀬渡りが時間切れの判定（あと1隊で総崩れの瀬戸際）だった。火計は深山で3回使われ、見せ旗はどちらでも使われなかった。

## 動かし方

別の種で1合戦を最後まで動かす（記録は `battles/seed-7/` に保存）:

```bash
python3 -m cortegis battle --seed 7
```

100合戦を集計する（数秒）:

```bash
python3 -m cortegis batch --count 100
```

代表の合戦を同じ種で再現し、記録と一致するか確かめる:

```bash
python3 -m cortegis verify battles/seed-58
```

報告と記録の食い違いを調べる:

```bash
python3 -m cortegis check battles/seed-58
```

テスト（約1秒）:

```bash
python3 -m unittest
```

ほかに、`report`（`narration.md` から `report.md` を作る）と `sensitivity`（条件を変えて勝率を比べる、30秒前後）があります。`batch` と `sensitivity` は `--out <フォルダー>` で結果を保存します。

`battle` が自動で作るのは記録と、事実だけの抜き書き（`digest.md`）までです。読み物としての報告は、`narration.md` を書いてから `report` で組み立てます。

## 二つの戦場

| | 瀬織ヶ原 | 朧谷 |
|---|---|---|
| 広さ | 13×9マス | 31×19マス |
| 地形 | 平地、森、丘、川、橋 | 左に加えて、5段階の標高、険しい山、街道、浅瀬、村（湿地も使える） |
| 視界 | すべて見える | 遠くの敵、尾根の陰、森や村に潜む敵は見えない |
| 命令 | 攻撃、進軍、守備、援護、後退、待機 | 左に加えて、伏兵と罠 |
| 仮の軍師 | `rule` | `scheme`（誘い込み、裏道からの奇襲、高地の構え、正面からの押し） |

朧谷で合戦を動かす:

```bash
python3 -m cortegis --scenario config/scenario_oborodani.json battle --seed 125 --out battles/oborodani-125
```

- **伏兵**: 森などに隠れた隊は、隣に来るまで見つからない。最初の一撃は威力1.45倍で、相手の士気も下げる。
- **罠**: 2ターンかけて仕掛ける。1隊につき2つまで。踏んだ隊は兵の8%を失い、足が止まる。知略の高い将は見破ることがある。
- **高低**: 高い側からの攻撃は強く、低い側からは弱い。高地の弓は1マス遠くまで届き、遠くまで見渡せる。
- 数値は `config/balance_wide.json`（`balance.json` への上書き）にある。地形は `python3 tools/make_map.py 5 --write` で作った。種を変えると別の地形になるが、地名と布陣は手で合わせる。
- [100合戦の集計](results/batch-100-oborodani/summary.md)

### 七日間の戦（1ターン1時間、最大150ターン）

朧谷と同じ地形で、何日も続く戦を動かす。1マスは約1km、戦場は約31×19kmとみなす。

```bash
python3 -m cortegis --scenario config/scenario_oborodani_week.json battle --seed 57 --out battles/oborodani-week-57
```

- **行軍**: 1ターンに槍・弓は街道2マス、平地1マス。騎馬は街道3マス、平地1マス。森や山は何時間もかけて越える。
- **昼と夜**: 開戦は朝6時。19時から翌5時までは夜で、視界は3マス、攻撃は弱まる。戦っていない敵の陣に忍び寄れば夜襲になる。
- **疲れと回復**: 戦いと行軍で疲れ、攻撃が最大4割弱まる。本陣や押さえた村の近くで休むと、失った兵の4割までが少しずつ戻る。
- **軍議**: 仮の軍師 `campaign` は毎朝5時に策を選び直す。五日目からは決戦を挑む（大きく優勢なら三日目から）。
- 数値は `config/balance_week.json`。[100合戦の集計](results/batch-100-oborodani-week/summary.md)

### 八谷の戦い（10対10、61×37マス）

朧谷の約4倍の広さで、十隊どうしが足かけ七日を戦う。山なみが三筋の道を隔て、渡り場は大橋と四つの浅瀬。

```bash
python3 -m cortegis --scenario config/scenario_yatsudani.json battle --seed 16 --out battles/yatsudani-16
```

- **挑発**: 4マス以内の見えている敵将を怒らせる。効くと4ターン、軍師の命令を聞かずに挑発した隊を追う。猛進・功名の将はかかりやすく、冷静・慎重な将や知略の高い将はかかりにくい。
- **見せ旗**: 2ターンかけて偽の陣を立てる。敵の軍師には本物の部隊とまったく同じに見える。2マスまで近づかれるか、本物の姿を見られるとばれる。1隊につき3回まで。
- **火計**: 隣の森（弓は2マス先まで）に火を放つ。中の隊は敵味方を問わず毎ターン兵の9%と士気を失う。3ターン燃え、隣の森へ燃え移ることがあり、跡は隠れられない焼け跡になる。1隊につき3回まで。
- **総崩れ**: 戦える部隊が残り2隊まで減った軍は負け。
- 仮の軍師 `grand` は、朝の軍議で「誘い込み」「大回りの奇襲」「高地の構え」「一筋突破」から策を選び、隊を囮、伏兵、見せ旗、別動隊などに分ける。
- 数値は `config/balance_grand.json`（一週間の設定への上書き）。地形は `python3 tools/make_wide_map.py 1 --write` で作った。
- [100合戦の集計](results/batch-100-yatsudani/summary.md)

### 二人のエージェントに采配させる

`tools/duel.py` は、別々に動く二つのAIエージェントを両軍の軍師にする進行役と、軍師が使う道具。進行役は軍ごとのフォルダーに、その軍から見えるものだけを書き出す。両軍の命令書がそろうと1〜8時間進み、大きな動きがあれば早めに止まる。

```bash
python3 tools/duel.py host /tmp/duel --until 150 --save battles/yatsudani-duel-1
```

軍師には `/tmp/duel/west`（または `east`）の `brief.md` を読ませ、`wait` と `send` をくり返させる。命令書は `replies.json`、軍師の読みは `councils.json` に残り、`verify` はその命令書から合戦を再現する。フォルダーは分けてあるが、互いのファイルを読めないように閉じてはいない。

三戦目から、二人のエージェントの戦場は `config/scenario_yatsudani_duel.json` を使う。地図と隊は八谷と同じ。決まりは、三戦目では `config/balance_duel.json` で足し、今は `config/rules_v1.json` を使う。保存済みの合戦は、それぞれの設定で再現するので変わらない。

- **通り抜け**: 味方の列を3隊まで通り抜け、向こうの空いたマスへ出られる。壊走した隊も味方の間を抜けて逃げる。怒って敵を追う隊だけは、前の味方が止める。
- **敵を避ける道**: 進軍と後退は、ほかに道があれば、見えている敵の隣を通らない。
- **潜伏**: 隠れたまま手を出さず、敵をやり過ごす。1マスまで近づかれなければ見つからない。
- **射撃**: 弓隊がその場から動かずに、狙った敵を射る。

最初の対決の記録は `battles/yatsudani-duel-1`（[戦況報告](battles/yatsudani-duel-1/report.md)は、大きく動いた24の時刻だけ）、画面は `mockups/yatsudani-duel.html`。

二戦目は `battles/yatsudani-duel-2`（[戦況報告](battles/yatsudani-duel-2/report.md)は25回分）、画面は `mockups/yatsudani-duel-2.html`。指示文では一戦目に触れていないが、起動の仕組みで依頼文が両軍師に添えられ、一戦目の決着と見せ旗の見分け方が伝わっていた（三戦目も同じ）。

三戦目は `battles/yatsudani-duel-3`（[戦況報告](battles/yatsudani-duel-3/report.md)は25回分）、画面は `mockups/yatsudani-duel-3.html`。

四戦目からは、ルール第1版で、仕様だけを渡した隔離した軍師に戦わせる。途中で止まっても、同じ命令で続きから始められる。

```bash
python3 tools/battle.py battles/yatsudani-duel-4 --scenario config/scenario_yatsudani_duel.json
```

その四戦目の記録は `battles/yatsudani-duel-4`（[戦況報告](battles/yatsudani-duel-4/report.md)は19回分）、画面は `mockups/yatsudani-duel-4.html`。

（第3版で終わりにした取り組み）戦で得たノウハウを版を重ねて育て、効き目を小さな戦場で測る仕組みは `knowhow/README.md` にある。`tools/learn.py` が記録からノウハウを書かせ、`tools/trial.py` が二つの版を東西を入れ替えて6戦させる。戦場は `tools/make_trial_maps.py` で作る。どちらの道具も、隔離した `claude -p` を起動する。

五戦目は、ルール第2版で戦った（`config/scenario_yatsudani_free.json`。決まりは `docs/rules_v2.md`）。第1版との違いは、開戦前に軍師が各隊の置き場所を選ぶことだけ。本陣から8マス以内で、5時間の行軍で着けるマスから選ぶ（川・浅瀬・橋・険しい山は除く）。街道沿いは遠くまで、森や坂の先は近くまで置ける。範囲は `config/rules_v2.json` で変えられる。選んだ場所と狙いは `deploy.json` に残る。

```bash
python3 tools/battle.py battles/yatsudani-duel-5 --scenario config/scenario_yatsudani_free.json --west 堅守 --east 奇策
```

その五戦目の記録は `battles/yatsudani-duel-5`（[戦況報告](battles/yatsudani-duel-5/report.md)は15回分）、画面は `mockups/yatsudani-duel-5.html`。最後の2時間、深見静馬が空いた隣マスへ回らず、味方のいるマスを選んで動けなかった。攻めの命令の道選びの弱点で、同じ局面から深見が回れた場合は本陣が守られる。記録の勝敗はそのままにしている。

六戦目からは、ルール第3版を使う（`config/scenario_yatsudani_v3.json`、決まりは `docs/rules_v3.md`。道具の既定）。第2版との違いは、`attack` と `support` で敵へ向かう槍と騎馬が、敵と組み合っている味方を避けて空いた脇へ回ることだけ。

`--west`、`--east` は軍師の流儀（`config/styles.json`）。何を重んじるかを2〜3文で、その軍の軍師にだけ渡す。付けなければ仕様だけになる。

作戦の一覧と効果の数値は `mockups/tactics.html`（作戦の手引き。損害の計算と、挑発の確率の早見表つき）。

| | 一戦目 | 二戦目 | 三戦目 | 四戦目 | 五戦目 |
|---|---|---|---|---|---|
| 勝者 | 朱浜軍（本陣制圧） | 朱浜軍（時間切れの判定） | 白嶺軍（敵の総崩れ） | 朱浜軍（本陣制圧） | 朱浜軍（本陣制圧） |
| 長さ | 97ターン | 150ターン | 149ターン | 126ターン | 75ターン |
| 残る兵（白嶺・朱浜） | 39%・34% | 25%・37% | 30%・9% | 45%・44% | 62%・53% |
| 潰滅した隊（両軍計） | 6 | 9 | 10 | 6 | 3 |
| 目立った手 | 橋への挑発、本陣への単騎駆け | 罠と伏兵の応酬、騎馬二隊の大迂回、森ごと焼く火計 | 挑発の釣り合い、旗と罠と伏兵の重ね技 | 橋の西の罠の袋、手薄な本陣への大回り | 騎馬二隊の北回りと、本陣への夜襲 |

朧谷と八谷の観戦画面は立体で、回す、寄る、上や低くから見ることができる（`mockups/diorama.js`。描画に three.js 0.170.0 を配信元から読むため、開くときに通信が要る。読めないときは平面の地図になる）。山の高さと人の大きさは見やすく誇張し、小さな兵ひとりが約50人を表す。

観戦画面は `mockups/build.py` で作る（`mockups/yatsudani.html`、`mockups/oborodani-week.html`、`mockups/viewer.html`、`mockups/oborodani.html`）。

## 毎時進む合戦

実際の時刻に合わせて、1時間に1ターンずつ進める。開戦を朝6時にすると、合戦の中の時刻と実際の時刻がそろう。

合戦を用意する（一度だけ。開戦は次の朝6時、日本時間）:

```bash
python3 -m cortegis --scenario config/scenario_oborodani_week.json start battles/live
```

今の時刻まで進める（毎時）:

```bash
python3 -m cortegis tick battles/live
```

画面を作り直す（毎時）:

```bash
python3 mockups/build.py battles/live --site site
```

`tick` は経過時間から進めるターン数を決めるので、実行が遅れても抜けても次で追いつく。続けて二度動かしても余分には進まない。`site/` を同じ場所に置き直せば、開いたままの画面も1分ごとに確かめて続きを取り込む。毎時の実行と、画面の置き場所は、まだ用意していない。

## 1合戦の記録

| ファイル | 中身 |
|---|---|
| `battle.json` | 使った設定、開始時と終了時の状態、勝敗、部隊長同士の対戦履歴 |
| `turns/turn_NN.json` | そのターンの命令、出来事、交戦、命令の結果、前後の盤面 |
| `digest.md` | 上の記録から作った、人が読むための抜き書き |
| `narration.md` | 報告の本文（人かAIが書く） |
| `report.md` | 本文に戦況図と兵力を付けた完成版 |

## 中の構成

| 場所 | 役割 |
|---|---|
| `config/balance.json` | 強さの数値、発動率、見どころの点数。調整はここだけで済む |
| `config/scenario_seorigahara.json` | 地図、両軍、部隊長、固有スキル |
| `cortegis/engine.py` | 1ターンの同時解決 |
| `cortegis/orders.py` | 命令の検証。不正なら待機にして記録 |
| `cortegis/view.py` | 軍師に渡す盤面。敵の命令と狙いは含めない |
| `cortegis/strategists/` | 軍師の差し替え口と、仮の軍師 |
| `cortegis/runner.py` | 進行役。`advance()` で1ターンだけ進められる |
| `cortegis/record.py`、`draw.py`、`report.py` | 記録、戦況図、報告の組み立てと検査 |
| `cortegis/batch.py` | 集計 |
| `prompts/report_prompt.md` | 将来、報告をAPIで書かせるための指示文 |

## ルールの要点

- 盤面は13×9マス。地図と初期配置は180度の点対称なので、地形の有利不利はない。
- 1ターンの順番は、命令の検証 → 性格による逸脱 → 移動 → 戦闘 → 士気と壊走 → 立て直し → 本陣と勝敗。
- 槍は騎馬に、騎馬は弓に、弓は槍に強い。
- 士気が10以下になると壊走し、25以下（壊走寸前）でも損害を受けると20%の確率で崩れる。壊走した隊は本陣へ逃げ、敵から離れると立て直すことがある。
- 勝利は、敵本陣を3ターン続けて占めるか、敵に戦える部隊がなくなったとき。
- 24ターンで決着しなければ、接近度40%と残存兵力60%で判定する。差が2ポイント未満なら引き分け。

## 後から足すとき

- **AI軍師**: `decide(view)` を持つクラスを作り、`cortegis/strategists/__init__.py` の `REGISTRY` に足す。シナリオの `strategist` か `--west` / `--east` で軍ごとに選べる。例外や壊れた返答は待機として扱うので、合戦は止まらない。
- **1時間に1ターン**: 状態はすべてJSONで、乱数は種とターン番号から毎回作る。保存した状態を読み、`advance()` を1回呼べば続きになる（毎ターン保存と読み直しをしても結果が同じことはテスト済み）。
- **部隊長の追加**: シナリオの `units` に足す。人数の上限はない。戦況図の1文字（`glyph`）は重ならないようにする。
- **成長と因縁**: `battle.json` の `rivalries` に、交戦したターン、与えた損害、一騎打ち、勝敗が組ごとに残る。
