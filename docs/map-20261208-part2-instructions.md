# ビヨリ 作業指示書(続き): クラウドで作った地図の取り込みと、実通信の確かめ・ホシビヨリ

作成日: 2026-12-08 / 対象: Claude Code(作業フォルダ `C:\temp`)/ 報告は日本語 / **無人実行向け(利用者は席にいません)**

この文書は、`C:\temp` で開いた Claude Code に渡す指示書です。**`C:/temp/biyori-map-instructions-20261208.md`(もとの指示書)の続き**で、もとの指示書より、この文書を優先します。
第 0 部から順に進め、**途中で利用者に判断を求めずに最後まで進めて**、最後に報告書を書いて止まってください。
迷ったら、この文書 → もとの指示書 → 各リポジトリの `AGENTS.md` の順に従い、どれにも無ければ「変えない側」を選んで、迷ったことを報告書に書いてください。

---

## 1. いまの状態

利用者が PC の前にいない間に、チャットの Claude がクラウドの作業場で、もとの指示書の **第 1 部・第 2 部・第 3 部(コードと通信なしのテスト)・第 5 部** と、**地図の呼び名**(下の 1.1)を作り、commit しました(push はしていません)。
成果は git の束(bundle)にして `C:/temp/map-20261208/cloud/` に置いてあります。クラウドの報告は `C:/temp/map-20261208/cloud/cloud-result.md` です(先に読んでください)。

| リポジトリ | 束のファイル | ブランチ | 先頭の commit | もとにした main |
|---|---|---|---|---|
| ヤマビヨリ | `yamabiyori-map.bundle` | `feature/report-map`(第 1 部・第 2 部・呼び名 2 つ) | `6e4b6ea` | `869ae38` |
| ヤマビヨリ | 同じファイル | `feature/cloud-grid`(第 3 部。上のブランチを含む) | `5069396` | 同じ |
| コンシェル | `concierge-weekend-radar.bundle` | `feature/weekend-radar-name`(呼び名「週末レーダー」。**利用者が決めた**) | `13adc82` | `791061d` |
| コンシェル | `concierge-spread.bundle` | `fix/map-html-spread-frame`(第 5 部。上のブランチの上に置いた。**利用者の返事はまだ**) | `d26b8ac` | 同じ |

### 1.1 地図の呼び名(利用者の決定 2026-12-08)

ウリになる機能なので、利用者が呼び名を付けました。**文書・報告・レポートでは、この名前で呼んでください。**

| 地図 | 呼び名 | 名前のすぐ下に出す 1 行 | いまの状態 |
|---|---|---|---|
| ヤマビヨリの探索のレポートの地図 | **登山レーダー** | 予報から、行ける山を探す地図です。 | クラウドで入れた(`scripts/report_map.py` の `NAME`・`TAGLINE`) |
| ホシビヨリのレポートの地図 | **星空レーダー** | 予報から、星空の見える場所を探す地図です。 | **第 C 部で入れる** |
| コンシェルの答えの地図 | **週末レーダー** | 予報からすすめた場所の地図です。 | クラウドで入れた(`concierge/map.py` の `NAME`) |

- 「レーダー」は雨雲レーダーの連想で、今の観測と読まれやすい。だから、名前のすぐ下に上の 1 行を出し、雲を塗る地図には「雲は予報です(今の観測ではありません)。」と書く。
- ホシビヨリの「星空シミュレーター」は、今の名前のまま(変えない)。
- ヤマビヨリの展望図(診断モードの `--panorama`)の呼び名は「**天気入り360°パノラマ**」に決まった(利用者の決定 2026-12-08)。クラウドで入れた(`6e4b6ea`): `README.md`(節の見出しと説明。節へのリンクは `#panorama`)・`--panorama` の説明の文・`AGENTS.md`・`skills/yamabiyori/SKILL.md`・プラグインの説明・`CHANGELOG.md`。**図・レポートの節の見出し(「山頂からの展望」など)・画面に出る「展望図: <パス>」・引数とファイルの名前は変えていない**(テストが文字を確かめている。変えるかは利用者が決める。**この作業でも変えない**)。図そのものは、今までどおり「展望図」とも書く。
- 利用者の言葉(2026-12-08):「天気入りとつけるからには、雲の様子など精度を高めて行きましょうね」。雲の描き方の精度を上げるのは、**次の作業**(この作業では、展望図の雲の計算・描き方は変えない)。

クラウドでできなかったこと(この文書でやること):

- **実通信の確かめ**(クラウドの作業場からの Open-Meteo は、1 日の上限で断られた)。雲の格子の回数・時間は未実測。
- **Windows・この PC の Python での確かめ**(クラウドは Linux・Python 3.13)。
- **ホシビヨリ**(もとの指示書の第 4 部)。
- **本物の予報での見本と、全体の報告書**(もとの指示書の第 6 部)。

| 部 | すること |
|---|---|
| 第 0 部 | 始める前の確かめ(もとの指示書の第 0 部と同じ) |
| 第 A 部 | ヤマビヨリの束を取り込み、この PC でテストを通す |
| 第 B 部 | ヤマビヨリの実通信の確かめ(もとの指示書の 6.5)と、時間の目安の表 |
| 第 C 部 | ホシビヨリ(もとの指示書の第 4 部をそのまま) |
| 第 D 部 | コンシェルの束を取り込み、この PC でテストを通す |
| 第 E 部 | 見本と報告書(もとの指示書の第 6 部) |

## 2. 作業の決まり

もとの指示書の「2. 作業の決まり」を、そのまま守ります(保護領域を変えない・既定の動作を変えない・既存のテストの期待値を書き換えない・commit まで・`git add -A` を使わない・実通信は決めた回数だけ・429 で止まったらそのまま報告)。足す決まりは次のとおりです。

- **取り込んだ commit は書き換えない**(`git commit --amend`・`rebase`・`reset --hard` をしない)。直しが要るときは、同じブランチに新しい commit を足し、何を直したかを報告書に書く。
- 取り込みは `git fetch <束のファイル> <ブランチ>:<ブランチ>` だけを使う。**うまく取り込めないとき(先頭の commit が上の表と違う・fetch が失敗する)は、そのリポジトリの作業をやめて報告書に書く**(手で写し直さない)。
- 実通信の回数は、もとの指示書の表から、**Natural Earth の 2 回を除いたもの**(クラウドで取得済み。sha256 はコンシェルが取得したファイルと同じ値): ヤマビヨリ `--limit 3 --cloud-grid` 1 回、ヤマビヨリ 全 76 座 `--cloud-grid` 1 回、ホシビヨリ `generate_report.py --map real` 1 回。

## 3. 第 0 部: 始める前の確かめ

もとの指示書の「3. 第 0 部」の 1〜2 を行う(`C:/temp/map-20261208/` はすでにあるので、`progress.md` だけ足す)。
3 つのリポジトリが main で、`git status --porcelain --untracked-files=no` が空であること。main の commit が上の表の「もとにした main」と同じか、新しいこと(新しい場合は続けて、報告書に書く。古い場合は、そのリポジトリの作業をやめる)。

同じ名前のブランチがすでにあるとき(`git branch --list feature/report-map` など)は、取り込まずに、そのリポジトリの作業をやめて報告書に書く。

## 4. 第 A 部: ヤマビヨリの束を取り込む

`C:/yamabiyori` で:

```
git bundle verify C:/temp/map-20261208/cloud/yamabiyori-map.bundle
git fetch C:/temp/map-20261208/cloud/yamabiyori-map.bundle feature/report-map:feature/report-map feature/cloud-grid:feature/cloud-grid
git log --oneline -4 feature/cloud-grid
git switch feature/cloud-grid
./venv/Scripts/python.exe -X utf8 -m unittest
```

確かめること:

1. `feature/cloud-grid` の先頭が `5069396`(`feature/report-map` の `6e4b6ea` を取り込んだ commit)で、`48efa31`・`0ca1c45`・`8793fd1`・`c85ab4b`・`33940fe`・main の commit を含むこと(`git log --oneline --graph -7 feature/cloud-grid`)。`feature/report-map` の先頭が `0ca1c45` であること。
2. テストがすべて OK(クラウドでは `feature/cloud-grid` が `Ran 335 tests`・`OK (skipped=1)`、`feature/report-map` が 316 件。main は 282 件)。件数と最後の行を控える。**落ちるテストがあれば、直す前に、落ちた名前と理由を報告書に書く。** 原因が Windows・Python の版の違い(改行・パスの区切り・文字コード)で、既定の動作を変えずに直せるなら、新しい commit で直す。それ以外は直さずに報告する。
3. `git switch main` をしてから `./venv/Scripts/python.exe -X utf8 -m unittest` を実行し、main のテストの件数が変わっていないことを見て、`git switch feature/cloud-grid` に戻る。
4. 読んで確かめる(直さない。気づいたことを報告書に): `docs/report-map.md`、`cloud_grid.py`、`scripts/report_map.py`、`biyori_map/base.py`、`biyori_map/data/README.md`。もとの指示書の第 1〜3 部と食い違う所があれば、報告書に並べる。

クラウドの報告に書いた「もとの指示書との違い」(承知のうえの違い。直さない):

- 第 2 部の `--json-out` の `mountains` は、そのまま足した(コンシェル `791061d` の `collect/yamabiyori.py` の `output_problems` に通して、問題なし)。
- 出発地の定数と地図の枠は、`scripts/report_baseline.py` ではなく `cloud_grid.py` に置いた(格子と地図で同じ枠を使うため)。
- 輪の距離の文字は、北側に置けないとき(都市の名前と重なるとき)は、北西・北東・南…の順に置き直す。
- 全 76 座のマスの数は 272(見本は 255。枠を計算で決めたぶん、少し広い)。

## 5. 第 B 部: ヤマビヨリの実通信の確かめ

`feature/cloud-grid` で、もとの指示書の「6.5 実通信」を行う(1 回ずつ)。

1. `./venv/Scripts/python.exe -X utf8 mountain_weather_mvp.py --limit 3 --cloud-grid --json-out out/explore-limit3.json` を 1 回。画面の「雲の格子(下層の雲・0.25 度): …」の行(マスの数・取得できた数・状態・通信の回数・秒)と、「実行時間の内訳」の行を控える。**429(1 分の上限の待ち以外)が出たら、2 はしない。**
2. `./venv/Scripts/python.exe -X utf8 mountain_weather_mvp.py --cloud-grid --out out/explore.txt --json-out out/explore.json` を 1 回(全 76 座)。同じ 2 行を控える。
3. `./venv/Scripts/python.exe -X utf8 cloud_grid.py --check out/explore.json` を実行し、出た表(日ごとの、行ける山のマスの雲の段階)を、そのまま報告書に写す。**行ける山が「多い」のマスに並ぶ日があれば、その日と座数を報告書の先頭近くに書く**(直さない。利用者が見て決める)。
4. `./venv/Scripts/python.exe -X utf8 scripts/render_report.py --data out/explore.json --map --out out/explore-map.html` を実行する(通信しない)。できた HTML を `C:/temp/map-20261208/yama-explore-map.html` に写す(commit しない)。
5. 時間の目安: `AGENTS.md` の「長い作業の前に伝える」の表と `time_estimates.py` に、`--cloud-grid` を付けた探索の実測を、今ある行と同じ書き方で足す(1 回の実測であることを書く)。`skills/yamabiyori/references/report_style.md` の探索の手順にも、時間の目安を 1 行足す。`tests/test_wait_notice.py` が、表と `time_estimates.py` の食い違いを見ているので、テストを通す。
6. `CHANGELOG.md` の `[Unreleased]` の `--cloud-grid` の項の「実通信での回数・時間は未実測…」を、実測の値に書き換える。
7. テストを実行して commit(新しい commit。メッセージに、実測した回数・時間を書く)。

実通信で不具合が見つかったとき(格子の値が全部 `None` になる・`cloud_cover_low` が返らない、など): `cloud_grid.py` の範囲で直せるなら直して(保護領域は変えない)、テストを足し、新しい commit にする。直せないときは、そのまま報告する。

## 6. 第 C 部: ホシビヨリ

もとの指示書の「7. 第 4 部: ホシビヨリ」を、そのまま行う。ヤマビヨリの `feature/cloud-grid` の `biyori_map/`(部品・データ・`README.md`)と `tests/test_biyori_map_copy.py` を、中身を変えずにホシビヨリへ写す。

- **地図の呼び名は「星空レーダー」**(1.1)。図の枠(`map-panel`)の見出しと `<title>`、`docs/report-map.md`・`README.md`・`CHANGELOG.md` で、この名前を使う。名前のすぐ下に「予報から、星空の見える場所を探す地図です。」、雲の説明に「雲は予報です(今の観測ではありません)。」を出す。呼び名と 1 行は、ヤマビヨリの `scripts/report_map.py` と同じく、定数(`NAME`・`TAGLINE`)に置く。「星空シミュレーター」の名前は変えない。
- 写しの確かめの値(fingerprint)は `56571ccf7730c827db0b66334bca19af19627b838b0d2d6236ee17561d48c938`(コンシェル `791061d` の正本・ヤマビヨリの写しと同じ値)。ホシビヨリでも同じ値になること。
- `biyori_map/base.py` を直す必要が出たとき(ホシビヨリで要る部品が足りない、など)は、**先にヤマビヨリの `feature/cloud-grid` で直して commit し、テストを通してから**、ホシビヨリへ写す(2 つの写しを同じに保つ)。マークの絵・色・比は変えない。
- 番号のピン・夜の切り替え・代わりの候補・夜の雲(全部の層・全面)の手本は、`C:/temp/map-20261208/samples/build_hoshi_map.py` と `hoshi-map-sample.html`。
- ホシビヨリの「近すぎるピンを離す計算」も、`biyori_map.base.spread` に枠を渡して使う。

## 7. 第 D 部: コンシェルの束を取り込む

2 つのブランチがあります。**呼び名(`feature/weekend-radar-name`)は利用者が決めたもの。直し(`fix/map-html-spread-frame`)は、利用者の返事がまだ**で、呼び名のブランチの上に置いてあります(呼び名だけを先にマージできるように)。
どちらも、取り込んでテストを通すだけで、マージするかは利用者が決めます。

`C:/biyori-concierge` で:

```
git bundle verify C:/temp/map-20261208/cloud/concierge-weekend-radar.bundle
git bundle verify C:/temp/map-20261208/cloud/concierge-spread.bundle
git fetch C:/temp/map-20261208/cloud/concierge-weekend-radar.bundle feature/weekend-radar-name:feature/weekend-radar-name
git fetch C:/temp/map-20261208/cloud/concierge-spread.bundle fix/map-html-spread-frame:fix/map-html-spread-frame
git log --oneline -3 fix/map-html-spread-frame
```

`fix/map-html-spread-frame` の先頭が `d26b8ac`、その下が `13adc82`(= `feature/weekend-radar-name` の先頭)・main の commit であること。

`git switch fix/map-html-spread-frame` をして、`AGENTS.md` のとおりにテストを全部実行し(8〜10 分ほど)、最後の行を控える(クラウドでは `Ran 849 tests`・`OK`。`feature/weekend-radar-name` だけなら 847 件、main は 846 件)。終わったら `git switch main` に戻す。
`C:/temp/map-cloud-off.patch`(今朝の、地図の雲を出さなくする直し)は、**この作業では当てない・触らない**。同じ `concierge/map_html.py` を触るので、これらのブランチと一緒にマージするときに食い違いが出るかもしれない、と報告書の「決めてほしいこと」に書く。

## 8. 第 E 部: 見本と報告書

もとの指示書の「9. 第 6 部」を行う。足すこと:

- `C:/temp/map-20261208/result.md` の先頭に、**取り込みの結果**(束の確かめ・先頭の commit・この PC でのテストの最後の行と、クラウドの件数との違い)を書く。
- 報告書は、この PC で足した commit の分だけを各リポジトリの `docs/map-20261208-report.md` に書き、クラウドの分は `C:/temp/map-20261208/cloud/cloud-result.md` を指す(写さない)。
- 「決めてほしいこと」は、もとの指示書の一覧と、クラウドの報告の一覧を合わせたものに、この作業で出たものを足す。
