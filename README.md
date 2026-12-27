# ホシビヨリ (hoshibiyori)

![ホシビヨリ — 星空選びを楽しくする](assets/hoshibiyori_banner.png)

星景写真撮影に特化した天気予報AIプロジェクト。**「観測者に寄り添う」**を方針に、地表から空を見上げる星空撮影者の目線で、月・雲・光害・地形の条件が揃う「夜 × 場所 × 時間帯」を探す。

登山者向けの姉妹プロジェクト[ヤマビヨリ](https://github.com/ktakemaru/yamabiyori)と同じデータ源(Open-Meteo経由の気象庁MSM+ECMWF IFS)を使うが、評価の軸は独立に設計している。登山者が「稜線がガスに巻かれるか・濡れるか」を見るのに対し、星空撮影者は「頭上の空のどれだけが雲に覆われるか」「薄い巻雲で天の川のコントラストが消えないか」を見る。この違いは`CLAUDE.md`の「観測者に寄り添う」セクションに比較表として記録している。

[![tests](https://github.com/ktakemaru/hoshibiyori/actions/workflows/ci.yml/badge.svg)](https://github.com/ktakemaru/hoshibiyori/actions/workflows/ci.yml) ライセンス: [MIT](LICENSE)

> **Claude Code プラグインとして使う(最短)** — 1.6.0(個人利用向けの数値予報の整理ツール)です。
>
> ```bash
> claude plugin marketplace add ktakemaru/hoshibiyori
> claude plugin install hoshibiyori@hoshibiyori-marketplace
> ```
>
> 詳細・注意・未確認事項は[「Claude Code プラグインとして使う」](#claude-code-プラグインとして使う)を参照。

## できること(1.6.0、2026-12-28時点)

- **探索モード**(`explore_hoshibiyori.py`) — 直近14夜のうち月の条件が良い上位6夜について、登録済みの全897地点(主軸146件と、OSM展望データ由来の参考751件)を「月 → 雲 → 方角」の3段階漏斗で絞り込み、天の川銀河中心が狙える組み合わせをスコア順に出す(主軸と参考は別々の一覧)。レポート生成(下)は主軸146件だけを対象にする。
  - 天の川にこだわらない星空・星座モード(`--target stars`)もある。銀河中心の高度・方角・地形を条件にせず、雲・月・光害・暗い時間帯で選ぶ(詳しくは[「探索の目的を切り替える」](#探索の目的を切り替える--target))。
  - 月フィルタ: 天文薄明終了〜開始(太陽高度−18°)のうち月が沈んでいる、または新月に近い時間帯を、0.25度の格子(ECMWFと同じ)の代表点で計算し、同じ格子の地点で使い回す(下の「薄明・月の時刻の計算と保存」)。
  - 雲フィルタ: 時間別の**視界遮蔽雲量**(観測者より上の雲)が30%以下で連続1時間以上続く「晴れ間」があるものだけ残し、その晴れ間を「見頃」として表示。直近約3日は気象庁MSM(約5km格子)、それ以降はECMWF IFS(0.25°)を時刻ごとに自動結合。
  - 方角フィルタ: 対象天体の方位・高度を計算し、地形地平線(国土地理院DEM)を上回り、光害(Black Marble由来のスカイグロー指数ALR。日本で未較正の相対指数)が仮閾値以下の地点だけ残す。
  - 一覧に出さない地点(2026-12-16〜18): 登山が必要な地点は、`--include-mountaineering` を付けたとき(山小屋・テント泊など登山を前提に聞かれたとき)だけ出す。冬に道路・乗り物が止まる地点と年末年始に休む施設は、その期間の夜は出さない。星空の観察地として不自然な地点(トンネルなど)と、夜に入れない・閉業した地点は、いつも出さない(`site_access.py`)。
  - 近場の枠(2026-12-17): 1つの夜の一覧10件のうち5件までを、東京駅から直線150km以内の地点にする(離島は数えない。点数・`night_rank` は変えない。`near_quota.py`)。
- **レポート生成**(`generate_report.py`) — 探索結果を`report.html`に出力。「気軽コース」(東京から直線250km圏内で、離島・本格登山・リフト要の地点を除く)と「硬派コース」(距離・アクセスを問わず条件のみ)のTOP10(「星空撮影に適した日と場所は?」と聞くと両コースを示す。`scripts/report_courses.py`を使う)、夜景系スポットの別枠、2週間先までの中期見込み(ECMWF、雲量は晴天率の参考表示のみ)、気象庁天気図のスクリーンショット、気象衛星ひまわり赤外画像(「現況の雲の様子(参考)」)を含む。ひまわり画像は実況の参考表示のみで、スコア・順位・足切りには使わない。
- **星空レーダー**(`generate_report.py --map real`。2026-12-09) — 両コースの一覧の横の模式図を、海岸線つきの地図に替える(既定は今までの模式図。エージェントが利用者に見せるレポートを作るときは、頼まれなくても付ける。2026-12-10)。予報から、星空の見える場所を探す地図です。一覧と同じ番号のピン、夜の切り替え、その夜に条件を通ったほかの主な地点、地点を押すと出る「だめだった時の代わり」(10 km 以上離れた近い順の 3 か所)、東京駅からの輪、地図の全面の夜の雲(全部の層の雲量。2026-12-09 から、MSM 優先で、夜の暗い時間帯のうち、いちばん晴れる続きの 3 時間の値。雲は予報で、今の観測ではない)、雲海の上に出る見込みの地点の印(ピンの外側の青い輪と、カードの「雲海の上の見込み」)。カード・数値・順位は変えない。描く部分はビヨリコンシェルの地図の写し(`biyori_map/`。ヤマビヨリと同じ中身)、海岸線と都市は Natural Earth。説明は `docs/report-map.md`。
  - 1枚の地図(2026-12-11): 気軽・硬派の両コースを1枚にまとめ、番号は気軽コースが 1〜N、硬派コースはその続き(両方に入っている地点は気軽の番号)。
  - 予報のある全部の夜(2026-12-12): 暗い時間帯のある、予報のある全部の夜を選べ、ピンとカードは夜ごとの上位。MSM の範囲の外の先の夜は ECMWF で塗り、「先の予報なので、雲の出方は変わりやすいです」の1行を出す。先の夜の地点は、地図と同じ雲が少ない(30%未満の)所だけから選ぶ(少ない所が無い夜は0件。3晩先までの選び方は変えない)。0件の夜も、雲だけの地図を出す。
- **1つの夜を聞かれたときの星空レーダー**(`scripts/asked_night.py --map-html <ファイル>`。2026-12-12) — 答えをページにするとき、聞かれた夜だけの星空レーダーを書く(判定が「使える」ときだけ。番号は聞かれた夜の順位、雲は星空レーダーと同じ決まり)。先の夜は雲が少ない地点だけを選び、答えの一覧も地図の番号の順で書く。付けないときの画面は今までと同じ(手順は `docs/asked-night-flow.md`)。
- **週末ページ**(`scripts/weekend_page.py`) — レポートから週末の星空撮影ページを作る(通信しない)。`--map real` のレポートなら星空レーダーを載せ、ボタン・雲・ピンは聞かれた夜(`--dates`。既定は土曜と日曜)だけ、最初は地点のある最初の夜を開く(2026-12-12)。カードと全候補の一覧も聞かれた夜だけ。題は日付に合わせて「今週末」「来週末」か日付だけ。
- **1つの夜を聞かれたとき**(「明日のおすすめ」「29日の夜は?」など。`scripts/asked_night.py --plan`。通信しない) — その夜の暗い時間帯に天の川銀河中心が地平線より上に出るかを先に計算し、見えない夜は最初から星空・星座モードで調べる。天の川モードでその夜に条件を通った地点が無ければ、聞かずに星空・星座モードに切り替える。探索が要るときは時間の目安を1行伝えて、許可を待たずにそのまま実行する(手順と仮の値は `docs/asked-night-flow.md`)。
- **星空ガイドのパノラマの初期の向き**(`initial_facing`。2026-12-12) — 星空ガイドの解説 JSON に方位(0以上360未満)を書くと、パノラマがその向きで開く(省略時は今までどおり西 270°。書き方は `docs/sky_guide_style.md`)。
- **この時期の見どころ**(レポートの「概況」) — 今夜の空を、宵(暗くなってから22時まで)・夜半(22時〜翌2時)・明け方(翌2時〜明るくなるまで)に分け(境の時刻は仮の値)、高度15°以上に出る季節の星座・星団・銀河と惑星(金星・火星・木星・土星)を、時間帯ごとに最大4件(仮の値)出す。並べる順は「惑星(まとめて1件)→ 1等星を含む対象(天の川銀河中心も同じ扱い)→ 今が季節(その時間帯の中で南中する)→ そのほか」で(1等星を含む対象を先にするのは月の有無によらない。2026-11-29 から)、同じ中では `step1_astronomy/targets.json` の並び順(人気の順は作らない)。同じ星座・星の並びの対象は1件にまとめる。月明かりのある時間帯は、星団・星雲・銀河・天の川に「月明かりで見えにくい」と添える。今夜は見えない対象は末尾に、次に見える月(各月15日の計算)とともに出す。30日以内(仮の値)に極大がある流星群は、極大の日時(太陽の黄経から計算)、極大の夜に放射点が高度20°以上の時間帯(30分より短ければ時刻の代わりにそう書く)、その夜の月、日本の暗い空で見える数の目安を出す(街明かりがあるとずっと少なくなり、突発的な増減は予測できない)。冬の天の川の帯も1行出す。基準の地点・平らな地平線の目安で、地形・雲は見ていない。天の川モード・星空・星座モードのレポートに同じものを出す。
- **天体ショー**(レポートの「概況」。2026-12-24) — 「この時期の見どころ」の次に、今夜から14夜の話題を種類ごとに1件1行で出す: 流星群(「この時期の見どころ」から移した)、月と惑星・すばる・1等星の接近、満月(コールドムーンなどの呼び名・スーパームーン)・新月・半月、ダイヤモンド富士・パール富士。何も無い種類は出さない。通信しない。候補の順位には使わない。`scripts/sky_events.py` で同じ中身と、ふだんの答えに添える1文(`--topic`)・次の満月の呼び名(`--next-moon`)、`scripts/diamond_fuji.py --next` で場所ごとの次の時期が出る。決まりは `docs/agents-details.md`「天体ショー」。
- **光害の指数について(相対指数であること)** — 光害は、NASA Black Marble(VNP46A4、2025年)から Duriscoe et al. 2018 の手法で求めたスカイグロー指数 **ALR** です。**日本では較正していない相対指数で、空の明るさの絶対値(mag/arcsec²)やボートルスケールではありません**(全天平均で、標高・地形遮蔽は扱いません)。このため画面には ALR と順位だけを出し、足切りには仮閾値(ALR 10.66。以前の判定と同じ件数が通る値で、論文の目安値ではありません)を使います。以前の光害データと比べた上位の順位差は小さく(見込みの上位10件のうち6件が共通、上位2件は同じ。入れ替わりは光害の減点が2点前後違うだけで動く範囲)、最終的な判断は実地の経験に基づいて行ってください。
- **取得失敗の扱い** — Open-Meteoが429(利用上限)を返したら、本文の理由で種類を分ける。1分の上限(`minutely`)は65秒待って同じセルを取り直す(1回の実行で5回まで)。1時間・1日の上限と、理由が分からないもの(6回目の1分の上限も)は中止し、`report.html`を更新せず終了コード2で終わる。別経路やリトライの連打で回避はしない。失敗セル率(要求したユニークセルのうち取得に失敗した割合)が20%未満なら、`report.html`冒頭に警告バナーを出して続行する(終了コード0)。20%以上の場合も`report.html`を更新せず終了コード2(閾値は`grid_cache.py`の`FAILED_CELL_RATE_ABORT`)。MSMの範囲内かを決める基準地点(石廊崎)の予報が取得の失敗で取れないときも、中止して終了コード2。
  - 通信の間隔の調整: 直近60秒の通信の重さの合計を、1分あたり300回分(`cloud_forecast.PACING_LIMIT_PER_MINUTE`、1分の上限600の半分)までに抑えるよう、通信の前に待つ。
- **候補地点マスター**(`stargazing_spots.json`) — 星空撮影の専門家・愛好家サイトのWeb調査と外部リスト取り込みによる主軸146件(`spots`)と、OSM `tourism=viewpoint`由来の参考データ751件(`viewpoint_reference`)。各地点に`site_type`(暗い空/夜景系。ALRの仮閾値で分類)を付与。

## 見上げ型ハイブリッド雲量判定

`step5_cloud_forecast/elevation_cloud.py`。主指標はモデル本来の全層・下層・中層・上層雲量(MSM/ECMWFが直接出力する値)。気圧面別雲量(1000〜300hPa、各面の高度は毎時のジオポテンシャル高度)は**観測者より下の雲を差し引く**用途に限定し、山上の地点では雲海の上に出られるかを「雲海指数」として別に出す。低標高地点では視界遮蔽雲量はモデル本来の全層雲量に一致する。

設計の経緯(気圧面別雲量の全層ランダム重ね合わせが雲を平均+15.6pt過大評価していた検証など)は`docs/devlog.md`(開発ログ)に記録している。

## 星空ガイドと星空シミュレーター

「◯◯の星空」を、**時刻スライダー付きの星空シミュレーター**つきの1ページにまとめる機能です(例: 戦場ヶ原)。全天図とパノラマ(国土地理院の標高データから計算した稜線つき)が、時刻と向きに合わせて動きます。「狙える構図」のカードを押すと、その時刻・向き・画角の枠に切り替わります。月が出ている夜は月相つきで描きます。

エージェントは、場所を1つに絞って聞かれたとき(「◯◯の星空」「◯◯の詳細を教えて」「◯◯はどう?」など)にページで答えるなら、このガイドを作ります(広く聞かれたら星空レーダー。2026-12-11)。

数値と解説を分けて作るので、Claude Code でも Codex でも同じ形のページが出ます。

1. **数値**(`scripts/make_sky_guide.py`): 天体の方位・高度、月、天の川の帯、稜線、雲量(キャッシュにあれば)、出来事の一覧を、hoshibiyoriの既存ロジックで計算します。既定では通信しません。
2. **解説**(エージェントが書く): リード文・構図カード・周囲の山と方位・撮影メモ。数値は上の出来事の一覧から取ります。書き方は `docs/sky_guide_style.md`。
3. **描画**(`scripts/render_sky_guide.py`): 固定のテンプレートに、1と2のJSONを差し込んで1ファイルのHTMLにします(`out/` に出力。git管理外)。必須要素が欠けるとエラーになります。

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\make_sky_guide.py --spot 戦場ヶ原 --date 2026-10-09 --json-out out\senjogahara_data.json
# 解説JSON out\senjogahara_commentary.json を書く(docs/sky_guide_style.md)
.\.venv\Scripts\python.exe -X utf8 scripts\render_sky_guide.py --data out\senjogahara_data.json --commentary out\senjogahara_commentary.json --out out\senjogahara.html
```

恒星の座標(`skyguide/objects.json`)は標準的な恒星カタログ値の手入力で、**Hipparcosとの機械照合は未実施**です(見本の天体位置との差は最大0.11°)。

2026-10-09の見本から抽出したゴールデン(`tests/fixtures/sky_guide/`)を基準に、描画の回帰をテストで確認しています(見本のHTML自体は、以前の光害データを含んでいたため削除しました)。出典・免責は下の表と、生成ページの下部に入ります。

## ディレクトリ構成

| パス | 内容 |
|---|---|
| `step1_astronomy/` | 天体位置・薄明計算(Skyfield) |
| `step2_terrain/` | 国土地理院DEMタイルから方位角別の地形地平線仰角プロファイル |
| `step3_light_pollution/` | 光害(Black Marble由来のスカイグロー指数ALR。派生データ `data/`、手法 `METHOD.md`、年次の更新 `UPDATE.md`) |
| `step4_moonlight/` | 月明かりによる空の明るさ増加(Krisciunas & Schaefer 1991) |
| `step5_cloud_forecast/` | Open-Meteo雲量予報、見上げ型ハイブリッド雲量判定、格子セルキャッシュ、気象庁天気図取得、ひまわり赤外画像取得(`himawari_image.py`) |
| `step6_viewpoint_survey/` | OSM viewpoint収集(参考データ) |
| `step7_geocoding/` | 候補地点の順/逆ジオコーディング(Nominatim)、重複検出 |
| `tests/` | 単体テスト(ネットワーク不使用。`py -X utf8 -m unittest discover -s tests`) |
| `explore_hoshibiyori.py` | 探索モード本体 |
| `generate_report.py` | HTMLレポート生成 |
| `stargazing_spots.json` | 候補地点マスター |
| `curated_spots.json` | Web調査(星空撮影の専門家・愛好家サイト等)で集めた関東甲信越・中部の撮影名所を順ジオコーディングで座標確定した元データ(84件+要手動確認15件) |
| `areas.json` | おすすめエリア(7エリア)のバウンディングボックス定義。エリア代表点による雲量の事前スクリーニングに使う |
| `areas.py` | `areas.json`を読み込み、地点がどのエリアに属するかを判定する |
| `AGENTS.md` | AIエージェント(Codex / Claude Code)共通の運用ルール(短い) |
| `requirements.txt` | 必須の第三者パッケージ |
| `skyguide/` | 星空ガイドのライブラリ(数値計算・数値JSON・テンプレート・描画と検査) |
| `docs/` | `devlog.md`(開発ログ。設計の経緯・検証データ・今後の課題)、`sky_guide_style.md`(解説JSONの書き方)、`examples/`(星空ガイドの解説JSONの訂正例、読み取り専用)、`*-report.md`(作業の報告書: 接続の使い回し・通信の間隔の調整・天文計算の短縮・格子化と保存・1.1.0 と 1.2.0 のリリース準備ほか)、`asked-night-flow.md`(1つの夜を聞かれたときの流れ)、`v*-release-notes.md`(リリースの文の下書き)、`*-instructions.md`(作業の指示書) |
| `out/` | 星空ガイドなどの生成物の出力先(git管理外) |
| `scripts/` | `check_setup.py`(通信しない環境確認)、`make_sky_guide.py`・`render_sky_guide.py`(星空ガイド)、`sky_lookup.py`(解説に書く数値を数値JSONから引く)、`check_sky_guide_text.py`(解説の時刻の言い回しの照合)、`asked_night.py`(1つの夜を聞かれたときに、保存した探索の JSON で答えてよいかとモード・次にすることを出す。通信しない)、`asked_night_map.py`(1つの夜を聞かれたときの星空レーダー。`asked_night.py --map-html` から呼ぶ。保存に無い雲の値は通信して取る)、`sky_events.py`(天体ショー)、`diamond_fuji.py`(ダイヤモンド富士・パール富士)、`report_courses.py`(`report.html` から気軽・硬派コースの上位を取り出す)、`weekend_page.py`(今週末の星空撮影ページ)、`moon_nights.py`(月の条件だけで夜を絞る)、`warm_astro_cache.py`(薄明・月の時刻を先に計算して保存)、`measure_explore.py`(探索の実行時間の計測)、`measure_peak_memory.py`(子プロセスのピークメモリの計測、Windows用) |
| `site_access.py` | 地点の行き方の区分(登山が必要・観察地として不自然)と、冬に止まる期間の夜を一覧から外す決まり |
| `near_quota.py` | 1つの夜の一覧の近場の枠(東京駅から直線150km以内を5件まで) |
| `explore_json.py` / `schemas/` | `--json-out` の書き出しとスキーマ |
| `report_map.py` / `biyori_map/` | 星空レーダー(`docs/report-map.md`)。`biyori_map/` はビヨリコンシェルの地図の部品の写し |
| `astro_grid_cache.py` | 薄明・月の時刻を0.25度格子の代表点で計算し、結果を保存して使い回す(`--astro-grid`) |
| `CLAUDE.md` | Claude Code 向けの指示(`AGENTS.md` を取り込み、独立性・観測者の視点・DEM取得の注意・Artifactの公開だけを足す)。設計の経緯・検証データ・今後の課題は `docs/devlog.md` |
| `CHANGELOG.md` | 変更履歴(Keep a Changelog 形式。実際にmainにマージされた変更のみ) |
| `.claude-plugin/` | Claude Code プラグインの定義(`plugin.json`・`marketplace.json`) |
| `skills/hoshibiyori/` | プラグインのスキル(`SKILL.md`。手順・閾値・数値の正本は `AGENTS.md`) |
| `sky_highlights.py` | 「この時期の見どころ」の値(季節の星座・惑星・流星群) |
| `sky_show.py` | 「天体ショー」の値(流星群・接近・満月・ダイヤモンド富士)と、答えに添える1文。コマンドは `scripts/sky_events.py` |
| `moon_names.py` | 満月の呼び名(○○ムーン)・スーパームーン・中秋の名月 |
| `fuji_alignment.py` / `fuji_viewpoints.json` | ダイヤモンド富士・パール富士の計算と、見る場所の表。コマンドは `scripts/diamond_fuji.py` |
| `winter_milkyway.py` | 冬の天の川の帯(夜ごとの見え方。順位には使わない) |
| `requested_nights.py` | 聞かれた夜(`--nights`)を調べる。通信しない |
| `time_estimates.py` | 長い作業の時間の目安(実測だけ)と、`--estimate` の見積もり |
| `hb_paths.py` | 保存先(キャッシュ・天文暦・生成物)と読み取り専用の静的データの場所を決める。環境変数 `HOSHIBIYORI_DATA_DIR` に対応 |

## セットアップ

Python 3.13以降を想定(開発・動作確認は3.15 RC。3.13は依存の導入・`check_setup.py`・単体テストまで確認済みで、`generate_report.py`の通し実行は未確認)。

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 scripts\check_setup.py   # 通信しない環境確認(--network で Open-Meteo に1リクエスト)
.\.venv\Scripts\python.exe -X utf8 generate_report.py       # report.html を生成(所要時間は「通信を伴う処理」の実測を参照)
```

### 探索の目的を切り替える(`--target`)

`generate_report.py` と `explore_hoshibiyori.py` は `--target {milkyway,stars}` を受け付けます。

| 値 | 向く時期・目的 | 条件 |
|---|---|---|
| `milkyway`(既定) | 天の川を撮る(春〜秋) | 雲・月・光害に加え、銀河中心が地形の地平線を上回ることが必要 |
| `stars` | 冬、星座、明るい星や惑星を見る、天の川にこだわらない | 銀河中心の高度・方角・地形は問わず、雲・月・光害・暗い時間帯で選ぶ(天の川は対象外) |

星空・星座モードには、次の情報を足しています(どれも候補の選び方・順位・スコアには使っていません)。

- **空の開け具合**: 地形の地平線のデータがある地点(88地点)について、全方位(1°ごと)の稜線の高度の平均と最大、稜線が高度20°(仮の値)以下の方位の割合を計算します。一覧とレポートのカードには「稜線の平均 8°・最大 24°」(データの無い地点は何も出しません)、`--json-out` の候補には `sky_openness`(`ridge_mean_deg`・`ridge_max_deg`・`open_fraction`・`open_alt_deg`。データの無い地点は `null`)を出します。このモードは方角を判定しないので、谷底の地点が暗さだけで上位に出ることがあり、その目安です。
- **冬の天の川の帯**: 銀河座標の経度120〜220°・緯度0°(カシオペヤ〜ぎょしゃ〜オリオン〜おおいぬ)を10°ごとの点で代表し、基準地点の暗い時間帯のあいだ30分ごとに高度を計算します。帯の点の半分以上が高度20°(仮の値)以上に出ている時間帯と、帯の平均の高度が最大になる時刻・そのときの帯のいちばん高い点の高度と方角、月が出ている時間を、夜ごとに1行出します(一覧とレポート。`--json-out` では `scanned_nights[]` の `winter_milky_way`)。平らな地平線の目安で、地形・雲は見ていません。

MSMの範囲の外の夜(見込み)には、どちらのモードでも「ECMWFだけの予報(目安)」の印を、一覧の候補の行とレポートのカレンダーに付けます。

`stars` のレポートは `report_stars.html` に出力され、`report.html` は上書きしません。例: `.\.venv\Scripts\python.exe -X utf8 generate_report.py --target stars`。
`milkyway` の候補が少ない(5件未満)ときは、レポートの末尾にこの案内が出ます。

### 薄明・月の時刻の計算と保存(`--astro-grid`)

待ち時間を短くするため、天文薄明と「月の影響が小さい時間帯」は、地点ごとではなく **0.25度の格子(ECMWFの予報と同じ切り方)の代表点**で計算し、同じ格子の地点で使い回します。計算した結果は `step1_astronomy/astro_cache/`(`HOSHIBIYORI_DATA_DIR` を設定したときはその下。git管理外)に1夜1ファイルで保存し、次の実行からは読むだけです。計算の条件(格子の刻み・月の判定の閾値・サンプルの間隔・天体暦・保存の形式の版)が変わると保存済みは使わず、7日より前の夜のファイルは読み込みのときに消します。

- ずれの目安: 地点ごとに計算した場合との差は、全897地点 × 6夜で、薄明の時刻が最大0.6分(95%点0.5分)。無月時間帯の開始・終了も95%点で0.5分ですが、月の出・月の入りが判定の刻み(15分)の境目にかかる0.2%(5382件中12件)では15分ずれます(`docs/astro-grid-cache-report.md`)。対象天体の方位・高度、雲量・光害・地形の判定は今までどおり地点ごとです。
- 従来どおり地点ごとに計算するには `--astro-grid site`(`explore_hoshibiyori.py`・`generate_report.py` 共通。保存は読まない・書かない)。
- 先に計算しておく(通信しない): `.\.venv\Scripts\python.exe -X utf8 scripts\warm_astro_cache.py --days 30`(登録済みの全地点の格子について、今日から30夜分。1夜ごとに保存するので途中で止めても大丈夫です)。

### 探索結果を JSON で書き出す(`--json-out`)

`explore_hoshibiyori.py --json-out <ファイル>` で、探索結果をスキーマ `hoshibiyori-explore/1`(`schemas/hoshibiyori-explore.schema.json`)の JSON に書き出します(ほかのプログラム、たとえばビヨリコンシェルが読むための出力)。近日中の候補(`finals`)と見込み(`outlooks`)を画面の上位N件で切らずに全件入れ、使った閾値・候補の夜・取得の集計・版と commit も入ります。時刻はオフセットつき、欠損は `null`。`--target`・`--astro-grid` と併用でき、通信の量は変わりません。終了コード0のときだけ書き(一部の予報が取れなかった回は `fetch.status` が `partial`)、終了コード2のときは書かず、既にあるファイルにも触れません。例: `.\.venv\Scripts\python.exe -X utf8 explore_hoshibiyori.py --target stars --json-out C:\temp\hoshi-stars.json`。スコアは `finals` と `outlooks` で式が違い、絶対値を比べられません(各候補の `score_kind`)。星空・星座モード(`--target stars`)はスコアを順位に使わないため、`score` は `null` です(順位は `rank` を見てください)。`nights` は候補の夜(月の条件で上位の夜)だけですが、`scanned_nights` には走査した全部の夜が日付順に入り、候補に選ばれたか(`selected`)と、選ばれなかった理由のコード(`not_selected_reason`: `no_sunset_or_sunrise`・`no_astronomical_darkness`・`no_moon_free_window`・`not_in_top_n`)が付きます。`scanned_nights` はスキーマの必須項目です(この項目が入る前の出力は、今のスキーマの検査を通りません)。

**地点の変わらない ID**: 候補の `site_id` と、全地点の一覧 `site_index`(候補に入らなかった地点も入る)の `site_id` は、`stargazing_spots.json` の `id` です。同じ名前の地点が37組あるので、名前ではなく `site_id` で見分けます。一覧の `label` は見分けるための言い方(名前(市町村)。それでも重なる地点は ID を添える)です。この2つもスキーマの必須項目です。一覧の `origin` は地点の出どころで、候補の `origin` と同じ値です(`curated`・`curated+test_site`・`curated+viewpoint`・`curated_external` が主軸、`viewpoint`・`test_site` が参考。`viewpoint` は OpenStreetMap の展望データ[ODbL]由来。2026-11-27 追加、必須項目)。

**夜に見られるもの(`highlights`、2026-11-27 追加)**: レポートの「この時期の見どころ」(`sky_highlights.py`)と同じ値を、文でなく値として入れます。`highlights.by_night` は夜の始まりの日付(`scanned_nights[]`・`requested_nights[]` の `night_date`)で引き、時間帯(宵・夜半・明け方と始まり・終わり、月が出ているか)ごとに、対象の ID・名前・種類・見える時間帯・最も高い時刻と高度、その夜は見えない対象(`not_visible`、ID つき)が入ります。流星群(`highlights.showers`、30日以内に極大があるもの)は夜によらないので1回だけで、極大の時刻・極大の夜に放射点が高い時間帯・出現数の目安(理想の条件での `zhr` と、日本の暗い空で見える数の `japan_peak_hourly`・`japan_hourly_text`)と注意の文が入ります。`basis` は何を基準にした目安か(基準の地点・平らな地平線、地形・雲は見ていない)。星表と照らしていない座標の対象には `coordinates_unverified: true` が付きます。暗い時間帯が無い夜は `null`、走査した14夜の外の夜(`--nights` で指定した、`none_reason: out_of_scanned_range` の夜)はキーがありません。`--json-out` のときだけ計算します(主軸146地点・14夜で約10〜14秒)。探索・順位・スコアには使いません。

**聞かれた夜を必ず調べる(`--nights 2026-11-28,2026-11-29`)**: 夜の始まりの日付を指定すると、月の条件で上位6夜に入らない夜も調べ、`requested_nights[]` と画面の数行に出します(指定しないときは、この項目も画面の行もありません。候補・順位・スコアは変わりません)。

- `window_kind`: `moon_free`(月の無い暗い時間帯で調べた)/ `dark`(月の無い時間帯が無い、または最小の晴れ間の1時間より短いので、暗い時間帯ぜんぶで調べた)/ `none`(調べていない。理由は `none_reason`)。月は `moon`(出ている時間・区間・輝面比。基準地点)。
- 地点ごとの `status`: `passed` / `failed`(`reasons`: `cloud_filter`・`light_pollution_filter`・`direction_filter`[天の川モードだけ])/ `not_examined`(`not_examined_reason`)。閾値は候補と同じで、スコアは出しません(`null`)。地点が多いので、`sites` には条件を通った地点の全部と、主軸146地点を入れ、残りは `counts` の件数だけです。**`window_kind` が `dark` の夜の `passed` は、月を条件にしていません**(月が出ている時間帯も含めて調べています。月のことは `moon` を見てください)。
- 地点ごとの `night_rank`(2026-11-27 追加): その夜の中の順位(`group` ごとに1から)。`passed` の地点だけに付き、ほかは `null`。星空・星座モードは、どの夜も `outlooks` と同じ「光害(ALR)が小さい→月の影響が小さい時間が長い順」です(予報が MSM の夜の `finals` は晴れ時間を先に見るので、並びが違うことがあります)。天の川モードはスコア順で、予報が MSM の夜(候補の夜は `regime`、それ以外は `forecast_regime`)は `finals`、ECMWF の夜は `outlooks` のスコアの式と並びです(スコアそのものは出しません)。候補の夜では、星空・星座モードは同じ夜の `outlooks` の `rank`、天の川モードは同じ夜の `finals`・`outlooks` の `rank` と、共通の地点どうしの並びが同じになります。
- **通信は増えません**: その回の通常の探索が取ったセル(1セルで全部の日が入っている)と、期限内の保存だけを読みます。通常の探索が取らないセル(候補が全部見込みの日の、光害で落ちる地点など)は `not_examined_reason: cell_not_fetched` になります。
- ECMWF だけの夜(`forecast_regime: ECMWF`)も同じ雲量の閾値で判定しますが、目安です。

依存パッケージは `requirements.txt` を参照: `skyfield`・`requests`・`numpy`(標高・光害タイルの配列処理)・`pillow`(ひまわり画像のモザイク化)。地上天気図の取得にはPlaywrightも使う(任意。未導入なら天気図セクションは省略される)。

テスト(ネットワーク不使用、標準ライブラリのunittest):

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

Skyfieldの暦ファイル(`de421.bsp`)は無い場合、初回実行時に自動ダウンロードされる(単体テストには不要)。キャッシュ・暦・生成物の書き込み先は、環境変数 `HOSHIBIYORI_DATA_DIR` を設定すると、そのフォルダに切り替えられる(未設定または空なら従来どおりリポジトリ直下。詳細は`AGENTS.md`第4節)。外部データ(DEMタイル・雲量予報・天気図・ひまわり画像)はすべてディスクキャッシュされ、同一データの重複取得を避ける設計になっている。

## Codexで試す

ChatGPTアプリのCodexで、コマンドを自分で打たずに試せます。事前に、Git と Python 3.13以降を入れておいてください。

1. Windows PCにChatGPTアプリをインストールして、サインインする。
2. Codexに切り替えて、「ファイル → フォルダを開く → 新しいフォルダ」で、hoshibiyori フォルダ(プロジェクト)を作る。
3. チャット欄で、Codexに次のように指示する。

> https://github.com/ktakemaru/hoshibiyori.git をこのフォルダに clone して、AGENTS.md の手順どおりにセットアップし、通信しない確認(check_setup と単体テスト)まで実行してください。

通信や承認を求められたら、内容を確認してから許可してください。`generate_report.py` は重い(Open-Meteo 約220回。所要時間の実測は[「通信を伴う処理」](#通信を伴う処理))ので、最初の確認には使わないでください。

共通のルールは `AGENTS.md` にまとまっています(Codexは `AGENTS.md` を読みます。Codexの既定の読み込み上限32KiBに収まるよう短くしてあり、設計の経緯は `docs/devlog.md` に分けています)。

「適した日と場所」を聞くときの流れ(探索 → 星空ガイド)は `AGENTS.md` 第11節にあります。月の条件だけで夜を絞るなら、通信なし・数秒の `py -X utf8 scripts\moon_nights.py` が使えます(雲量は未評価)。

エージェントに守らせたいこと(`AGENTS.md`に詳細): 姉妹プロジェクトのコードを参照しない、星空撮影者の目線で評価する、スコア・閾値・雲量判定は指示なしに変えない、外部サイトのキャッシュ・間隔・User-Agentを維持する、429は1分の上限だけ65秒待って取り直し(1回の実行で5回まで)、それ以外は中止する(別経路やリトライの連打で回避しない)。

## Claude Code プラグインとして使う

**位置づけ**: `version` 1.6.0。個人利用向けのツールで、公開サービスではありません。動作確認の範囲は Windows、Python 3.13(CI の単体テスト)、Python 3.15 RC(手元)。**macOS・Linux は未確認**です。

### インストール

GitHub のリポジトリをマーケットプレイスとして追加し、プラグインを入れます(書式は [Create a marketplace](https://code.claude.com/docs/en/plugin-marketplaces) と [Host and maintain a marketplace](https://code.claude.com/docs/en/plugins/host-marketplace) で確認)。

```bash
claude plugin marketplace add ktakemaru/hoshibiyori
claude plugin install hoshibiyori@hoshibiyori-marketplace
```

セッション内では `/plugin marketplace add ktakemaru/hoshibiyori` でも追加できます。`hoshibiyori-marketplace` は `.claude-plugin/marketplace.json` の `name`、`hoshibiyori` はプラグイン名です。

**注意**: この開発フォルダ(`.gitignore` 済みの約23GBのDEMタイル等を含む)を、そのままローカルのマーケットプレイスとして追加しないでください。必ず GitHub 経由で入れます。

### データ領域

プラグインの書き込み先(キャッシュ・天文暦・生成物の `report.html`・`out/`・`weather_map_commentary.json` など)は `${CLAUDE_PLUGIN_DATA}` で、環境変数 `HOSHIBIYORI_DATA_DIR` として渡されます(`hb_paths.py`)。場所は `~/.claude/plugins/data/<id>/` で、`<id>` はプラグイン識別子(`hoshibiyori@hoshibiyori-marketplace`)の英数字・`_`・`-` 以外を `-` に置き換えたもの、つまり `~/.claude/plugins/data/hoshibiyori-hoshibiyori-marketplace` です([Plugins reference](https://code.claude.com/docs/en/plugins-reference))。プラグインの更新後も残ります。

**最後のインストール先からアンインストールすると、既定でこのフォルダは削除されます**(再取得に時間のかかるキャッシュも消えます)。残したいときは `claude plugin uninstall hoshibiyori@hoshibiyori-marketplace --keep-data`([Plugin commands reference](https://code.claude.com/docs/en/plugins/cli-reference))。

### 初回セットアップ

1. 通信しない環境確認から始めます(`scripts/check_setup.py`。データ領域の場所も表示されます)。
2. Python の依存(`requirements.txt`)は、`${CLAUDE_PLUGIN_DATA}/venv` に venv を作って入れます。PyPI へ通信するため、**承認を得てから**行います(自動では入れません)。
3. 天文暦 `de421.bsp`(約17MB)は、無い場合の初回実行時に Skyfield が JPL(`https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp`)から自動ダウンロードします。手動で置く場合は、データ領域の `step1_astronomy/de421.bsp` に保存します。

### 通信を伴う処理

探索(`explore_hoshibiyori.py`)・レポートの生成(`generate_report.py`)・星空ガイドの雲量取得・天気図の取得は、何をするかと時間の目安を1行で伝えてから、そのまま行います(2026-11-29 から)。PyPI・天文暦の取得は、所要時間・通信先・回数・書き込み先を確認し、承認を得てから行います。

- `generate_report.py`: Open-Meteo API 約220回(主要146地点)。加えて気象庁(ひまわり・天気図)へも通信します。光害は同梱の派生データを読むだけで通信しません。
- `explore_hoshibiyori.py`(全897地点): Open-Meteo API 約620回。
- 所要時間の実測(2026-11-15、Windows、自宅回線):
  - 探索(全897地点・星空モード): 雲量のキャッシュが無い初回は約6分(通信617回)、同じ日の2回目は約10秒(通信0回)。
  - 2026-11-24 の実測(1回): 探索(全897地点・星空モード・`--nights` 1夜・JSON つき、雲量のキャッシュなし)は約4分(通信456回)、レポート生成(星空モード、雲量がキャッシュ済み)は約21秒(通信0回)。
  - レポート生成(主要146地点・天の川モード): 雲量がキャッシュ済みで約2分。**雲量のキャッシュが無い状態のレポート生成は 1.6.0 では未実測**です。
- 時間の見積もり(通信しない): `explore_hoshibiyori.py --estimate`・`generate_report.py --estimate`。天文計算の保存と、期限内の雲量の保存がどれだけあるかを読んで、実測から選んだ時間の目安を出す(探索も計算もしない)。探索・レポートの生成の始まりにも、同じ目安を標準エラーへ1行出す。時間の目安の表は `AGENTS.md` 第5節(値は実測だけ。正本は `time_estimates.py`)。
- 星空ガイドの雲量取得(`--cloud fetch --allow-network`。先に `--estimate`)。

**HTTP 429** は、1分の上限(`minutely`)なら65秒待って同じセルを取り直します(1回の実行で5回まで)。1時間・1日の上限と理由が分からないもの、6回目の1分の上限は中止します(終了コード2、`report.html` は更新しない)。別経路やリトライの連打で回避しません(`AGENTS.md` 第7節)。

### 更新

`plugin.json` で `version` を明示しているため、利用者に更新が届くのは **`version` を上げたときだけ**です。同じ `version` のまま新しいコミットをpushしても届きません。公式ドキュメントの「Release a new version」(上記 Host and maintain a marketplace)が根拠です。マーケットプレイスの自動更新は既定でオフで、利用者が `/plugin` で有効にするか、`claude plugin update hoshibiyori@hoshibiyori-marketplace` を実行します。

### 未確認事項

- venv の作成と、PyPI からの依存のインストール(プラグイン経由)
- `generate_report.py` の全体実行(プラグイン経由)
- macOS・Linux での動作

## データ出典と利用上の注意

本ソフトウェア自体はMITライセンス(`LICENSE`)だが、実行時に取得・表示する各データにはそれぞれの提供元の条件が適用される。生成されるレポート(`report.html`)のフッターにも同じ出典表示を自動で含めている。

確認日はいずれも 2026-10-24(一次情報のページを確認した日)。「未確認」は、一次情報で確かめられなかった点。

| データ | 提供元 | 条件(ライセンスと URL) | 必要な表示(本ツールでの表示) | 確認日 |
|---|---|---|---|---|
| 気象予報(雲量・気圧面・ジオポテンシャル高度) | [Open-Meteo.com](https://open-meteo.com/)(気象庁MSM・ECMWF IFSの数値予報を配信) | データは [CC BY 4.0](https://open-meteo.com/en/licence)。無料APIは[利用規約](https://open-meteo.com/en/terms)で**非商用に限る**(1日1万回・1時間5千回・1分600回未満)。元データとして JMA(JMA の条件)・ECMWF(CC BY)が挙げられている | データを表示する所の近くに Open-Meteo へのリンク(例「Weather data by Open-Meteo.com」)と、加工した旨。レポートのフッターに「Weather data by Open-Meteo.com」(リンク)・CC BY 4.0・雲量を加工した旨を表示 | 2026-10-24 |
| 標高(地形地平線) | [国土地理院 地理院タイル(標高タイル)](https://maps.gsi.go.jp/development/ichiran.html) | [国土地理院コンテンツ利用規約](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html)(令和7年11月20日改正、公共データ利用規約 第1.0版に準拠)。地理院タイル一覧では、標高タイルは「出典の記載のみで(申請なく)利用可能なもの」に分類 | 出典と、加工した旨。「出典：国土地理院 地理院タイル(標高タイル)を加工して作成」(フッター・地平線CSVの見出し) | 2026-10-24 |
| 光害(スカイグロー指数。**既定**) | [NASA Black Marble VNP46A4](https://ladsweb.modaps.eosdis.nasa.gov/missions-and-measurements/products/VNP46A4/)(DOI [10.5067/VIIRS/VNP46A4.002](https://doi.org/10.5067/VIIRS/VNP46A4.002))。手法は Duriscoe et al. 2018(CC BY) | NASA主導ミッションのデータは CC0(制限なし)。[NASA Earthdata のデータ利用ガイダンス](https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance)(2026-10-21更新)で引用を強く推奨 | 製品ページの推奨引用: NASA VIIRS Land Science Investigator-led Processing System. (2025). VIIRS/NPP Lunar BRDF-Adjusted Nighttime Lights Yearly L3 Global 15 arc second Linear Lat Lon Grid [Dataset]. NASA Level 1 and Atmosphere Archive and Distribution System Distributed Active Archive Center. https://doi.org/10.5067/VIIRS/VNP46A4.002 。製品の論文: Román et al. (2018), Remote Sensing of Environment 210, 113–143, doi:10.1016/j.rse.2018.03.017。派生データ(`step3_light_pollution/data/`)のみ同梱し、実行時の通信・トークンは不要。日本では未較正の相対指数(`step3_light_pollution/METHOD.md`) | 2026-10-24(Duriscoe の CC BY は 2026-10-23) |
| 地上天気図・予想天気図 | [気象庁ホームページ](https://www.jma.go.jp/bosai/weather_map/) | [気象庁ホームページについて(利用規約)](https://www.jma.go.jp/jma/kishou/info/coment.html)(公共データ利用規約 第1.0版に準拠)。一部のコンテンツは気象業務法(予報業務の許可・警報の制限)による制約あり。**プログラムでの自動取得についての記載は利用規約に見当たらない(未確認)** | 「出典：気象庁ホームページ(当該ページのURL)」と、加工した場合はその旨。フッターと図の下に表示 | 2026-10-24 |
| 気象衛星ひまわり画像(現況の雲の様子・参考表示のみ) | [気象庁ホームページ](https://www.jma.go.jp/bosai/map.html) | 同上 | 「出典：気象庁ホームページ (https://www.jma.go.jp/bosai/map.html)」。画像は実況で予報ではなく、スコアには使わない。Pillowが必要 | 2026-10-24 |
| 候補地点(OSM展望データ)・地名・座標(ジオコーディング) | © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)(Overpass API・Nominatim) | データは [ODbL 1.0](https://opendatacommons.org/licenses/odbl/)(改変・組み込んだデータを配布する場合は同じライセンス)。Nominatim は[利用方針](https://operations.osmfoundation.org/policies/nominatim/)(最大1リクエスト/秒、識別可能なUser-Agent、結果のキャッシュ必須、大量のジオコーディングは推奨されない、格子状の逆ジオコーディングなどの系統的な問い合わせは禁止)。本プロジェクトでは 2026-09 に、候補地点DB(757件)を逆ジオコーディングで構築し、星空撮影名所99件を順ジオコーディングした(2026-09-06)。どちらも1秒1リクエスト以下のレートリミッタを使った。外部リストの62件(2026-09-07)も逆ジオコーディングした(`docs/devlog.md` の記録。一括の問い合わせが利用方針に沿っていたかは**未確認**) | 「© OpenStreetMap contributors」と ODbL へのリンク。データとして配布する場合は、データ内か利用者が見る場所(README等)に表示([帰属表示ガイドライン](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines))。下の「データファイルのライセンス」 | 2026-10-24 |
| 天体位置 | JPL DE421 暦([Skyfield](https://rhodesmill.org/skyfield/)経由で自動取得) | Skyfield は MIT License。DE421 の利用条件は、JPL の一次情報を確認できていない(**未確認**。パブリックドメインとして扱われているという二次情報のみ) | 出典として「JPL DE421 暦(Skyfield経由)」を表示 | 2026-10-24 |
| 星空撮影名所(curated) | 星空撮影の専門家・愛好家サイト、自治体観光サイト等のWeb調査 | 地名・座標(Nominatim)のみを収録し、説明文は独自に要約。調査先の各サイトの利用条件は個別には確認していない(**未確認**) | — | — |
| 星空撮影名所(外部リスト、`curated_external` 62件) | `external_spots_20260907.csv`(場所名と座標の100件) | ChatGPT に星空の有名スポットを列挙させた場所名と座標のみのリスト(2026-09-07、本人が取得)。座標は個別に検証しておらず参考値 | — | — |

**アクセスの節度**: いずれの提供元に対しても、タイル/格子セル単位のディスクキャッシュ、新規取得時のポライトネス・ディレイ、識別可能なUser-Agentを維持している。これらを無効化しないこと。

**免責**: 本プロジェクトは数値予報データを個人の星景撮影計画のために整理・表示するツールであり、気象庁その他の機関による予報・警報ではない。予報の的中を保証せず、現地での判断は利用者自身の責任で行うこと。気象業務法上の「予報業務」として第三者に提供するものではない。

## 既知の制約(1.6.0)

直したものは [`CHANGELOG.md`](CHANGELOG.md) の 1.2.0・1.3.0・1.4.0・1.4.1・1.5.0・1.6.0 の節にある。残っているもの:

- **離島が上位に並ぶことがある**: 星空・星座モードの見込みは光害の小さい順(探索の一覧とレポートのカレンダー)、天の川モードのスコアも光害が小さいほど高いので、離島(八丈島・佐渡など)が上位に並ぶことがある。「気軽コース」(東京から直線250km圏内、離島などを除く)は、精密予報(MSM)の夜にだけ出る(`--map real` のレポートと、そこから作る週末ページでは、先の夜も、地図と同じ雲が少ない地点から夜ごとに出る)。星空・星座モードで1つの夜を聞いたとき(`--nights` の `night_rank`)も暗さの順に並ぶので、離島や遠い地点が上位に並ぶことがある。
- **地形データの無い地点の判定**: 地形の地平線のデータがあるのは全897地点のうち88地点だけ。天の川モードでは、無い地点を地平線0°(水平)として判定し、地形による遮蔽は見ない。春〜夏に、無い地点の見頃とスコア・順位がどう変わるかは確かめていない。
- **空の開け具合**は情報として出すだけで、順位・足切りには使っていない(データのある88地点だけ)。
- **`--nights`** は、その回の通常の探索が取った雲量(と期限内の保存)だけを使う。通常の探索が雲量を取らない地点は「調べていない」になる(「曇り」ではない)。
- **時間の目安**は、この開発に使っている PC での少ない回数の実測。未実測の作業がある(天の川モードの探索、雲量の保存が無いレポートの生成、星空ガイドなど。`AGENTS.md` 第5節の表)。
- **見積もり(`--estimate`・始まりの予告)**で「通信あり」が余分に出ることがある(冬に天の川モードの探索だけをしたあとなど)。「保存がそろっている」と出たときに実際の通信が必ず0回になるかは、確かめきれていない。
- **天気図の解説文**は手で更新するもので、古いとき(12時間を超えたとき)は表示しない。
- **見どころの時刻は目安**: 対象の見える時間は15分ごとの計算なので、実際の長さは前後15分ほど違うことがある。
- 「この時期の見どころ」の星・星団の座標(`targets.json` の `source` が「指示書の値。未照合」の対象)は、星表と照らしていない。どの時間帯に見えるかの目安だけに使う。流星群の表(`step1_astronomy/meteor_showers.json`)は、2026-11-24 に Wikipedia「List of meteor showers」と照らし、7件とも一致した(照らしたのはチャットの Claude)。4月こと・みずがめη・オリオン・しし座流星群の極大の日は、よく知られた日付との照合をしていない。日本で見える数(`japan_peak_hourly`)は国立天文台「主な流星群」の値(2026-12-24 にチャットの Claude が読んだ)。しぶんぎ座の 2027 年の目安(`year_hourly`)は、国立天文台の原文が未確認。
- 「天体ショー」には、月食は無い。満月の呼び名のうち、中秋の名月・十三夜は2027年だけ。中秋の名月(9月15日)は国立天文台の暦Wikiの一覧と一致した(2026-12-26 に確認)。十三夜(10月12日)は照合していない。
- ダイヤモンド富士・パール富士は計算による目安で、見る場所は3か所だけ。3か所とも立つ位置の座標は確認中で、数百m違うと日がずれる。山頂を1つの点として計算し、火口の幅・手前の木や建物・雲は見ていない。パール富士は公表された日付と照らしていない。
- レポートの見た目は、スマートフォンでは確かめていない。

### 既知の未確認事項

2026-10-24 の確認で、一次情報では確かめきれなかったこと(出典の表にも「未確認」と書いている)。

- **気象庁の天気図・ひまわり画像の自動取得**: 気象庁ホームページの利用規約に、プログラムでの自動取得についての記載が見当たらず、利用規約との関係を確かめきれていない。
- **天文暦 DE421 の利用条件**: JPL の一次情報を確認できていない(パブリックドメインとして扱われているという二次情報のみ)。
- **過去の Nominatim への一括の問い合わせ**: 2026-09 に、候補地点DB(757件)の逆ジオコーディング、星空撮影名所99件の順ジオコーディング、外部リスト62件の逆ジオコーディングを行った。一括の問い合わせが利用方針に沿っていたかは確かめきれていない。コードのレートリミッタは1秒1リクエスト以下。

## ステータス

1.6.0。ステップ1〜7まで実装・検証済み。**個人の星景撮影計画のために数値予報を整理するツールで、公開サービスではない**(上の免責を参照)。光害は日本で未較正の相対指数で、実地の経験と合わせて使う前提。今後の課題は`docs/devlog.md`「今後の課題」参照。変更履歴は[`CHANGELOG.md`](CHANGELOG.md)。

## ライセンス

本ソフトウェアのソースコードは[MIT License](LICENSE)で公開する。バナー画像(`assets/`)を含むリポジトリ内の独自コンテンツも同じ扱いとする。実行時に取得する外部データには上記「データ出典と利用上の注意」の各提供元の条件が別途適用される。

### データファイルのライセンス(MIT とは別)

次のデータファイルは、OpenStreetMap のデータ(Overpass API で取得した `tourism=viewpoint`、Nominatim による地名・住所・座標)を含む。これらの**データ部分は MIT ではなく [ODbL 1.0](https://opendatacommons.org/licenses/odbl/) の条件に従い**、© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) の表示が必要。

| ファイル | OSM 由来の内容 |
|---|---|
| `stargazing_spots.json` | `viewpoint_reference`(751件、OSM `tourism=viewpoint`)、`spots` の座標・`nominatim_display_name`・市区町村・都道府県(Nominatim) |
| `curated_spots.json`、`step7_geocoding/curated_spots_geocoded.json` | 座標・`nominatim_display_name`/`display_name`(Nominatim) |
| `stargazing_spots.bm.json` | 地点の座標・都道府県(上の `spots` から写したもの) |
| `step6_viewpoint_survey/viewpoints_kanto.json` | OSM `tourism=viewpoint`(1826件) |
| `step7_geocoding/candidate_sites.db` | OSM viewpoint と Nominatim の地名(757件) |
| `step7_geocoding/cross_dup_candidates_raw.json`、`step7_geocoding/pending_deletions_round2.json` | 上の地点の名称・座標の抜き出し |

これらが ODbL でいう「派生データベース」にあたるかどうか(量・利用の仕方による)は確認できていない(未確認)。安全側に、上のファイルのデータは ODbL に従うものとして扱う。

## 光害データの変更(1.0.0)

光害データは、当初 David Lorenz 氏の Light Pollution Atlas を検討・使用していたが、ライセンスが不明瞭なため、NASA Black Marble(VNP46A4)由来の自前計算(スカイグロー指数 ALR)に変更した。**以前のコミットには旧データが含まれる**(履歴は書き換えていない)。
