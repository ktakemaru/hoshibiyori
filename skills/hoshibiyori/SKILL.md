---
name: hoshibiyori
description: '「今週末の星空撮影に適した場所は」「◯◯の星空」「天の川はいつ見える」「星景撮影の天気」「星空ガイドを作って」のように、星空・天の川・星景写真の撮影に適した日と場所、地点の星空の見え方を聞かれたときに使う。月・雲量・光害・地形で夜と場所を絞り、星空シミュレーター付きの星空ガイドを作る。手順・閾値・数値の正本はプラグイン直下の AGENTS.md。'
when_to_use: '星空・天の川・星景写真の撮影計画、月明かりと雲量の見込み、地点ごとの星空ガイド(シミュレーター付き)、今週末の撮影候補ページ、天気図の解説の更新。'
allowed-tools:
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/check_setup.py")
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/moon_nights.py" *)
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/asked_night.py" *)
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/report_courses.py" *)
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/sky_lookup.py" *)
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/sky_events.py" *)
  - Bash(HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/check_sky_guide_text.py" *)
---

# ホシビヨリ(星景撮影の天気予報)

このスキルは**薄い層**です。手順・閾値・数値の正本は `${CLAUDE_PLUGIN_ROOT}/AGENTS.md` で、ここには節番号で案内するだけにしています(重複して書かない)。食い違いを見つけたら黙って直さず、ユーザーに報告します。

## 0. 最初にやること

1. **`${CLAUDE_PLUGIN_ROOT}/AGENTS.md` を Read する。** プラグイン直下の `AGENTS.md`・`CLAUDE.md` は自動では読み込まれません。設計の経緯は `${CLAUDE_PLUGIN_ROOT}/docs/devlog.md` に、独立性・観測者の視点は `${CLAUDE_PLUGIN_ROOT}/CLAUDE.md` にあり、必要な節だけ読みます(どの節かは AGENTS.md §2 の表が案内します)。
2. `${CLAUDE_PLUGIN_ROOT}` や `${CLAUDE_PLUGIN_DATA}` が**展開されずそのまま見えている**、またはファイルが見つからないとき:
   - カレントに `hb_paths.py` と `AGENTS.md` があれば、そのフォルダをルートとして使う。
   - 無ければ Glob で `~/.claude/plugins` 配下から `hb_paths.py` を探し、見つかったフォルダを使ってよいかを**ユーザーに確認する**(黙って決めない)。
   - データ領域が決まらないときは、別の場所へ書かずに止めて確認する。
3. カレントがリポジトリ(`hb_paths.py` と `AGENTS.md` がある)なら、展開されていてもそのフォルダをルートとデータ領域にする(AGENTS.md §5、仮の決まり)。どちらを使うか利用者に聞かない。

## 1. パスと環境変数

- `${CLAUDE_PLUGIN_ROOT}`(コードの置き場所。更新のたびに変わる)と `${CLAUDE_PLUGIN_DATA}`(更新後も残るデータ領域)は、Bash の環境変数としては入らず、**このスキル本文の文字列として置換**されます。コマンドの先頭に展開済みの値を付けて渡します。
- **読み替え(1文)**: AGENTS.md の `scripts/…`・`generate_report.py` などは `${CLAUDE_PLUGIN_ROOT}/` からの相対とし、AGENTS.md の `report.html`・`out/`・`weather_map_commentary.json`(とその `images` の相対パス)は、プラグイン利用時は「リポジトリ直下」ではなく**データ領域 `${CLAUDE_PLUGIN_DATA}` の下**と読み替える(`HOSHIBIYORI_DATA_DIR` を付けて実行する。AGENTS.md §4)。静的データ(`areas.json`・`stargazing_spots.json`・horizon CSV など)は `${CLAUDE_PLUGIN_ROOT}` 側のままです。
- **bash**: `HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}" python3 -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/check_setup.py"`
- **PowerShell**: `$env:HOSHIBIYORI_DATA_DIR="${CLAUDE_PLUGIN_DATA}"; py -B -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/check_setup.py"`(AGENTS.md §8: 出力を `>` や `|` で受けない)
- **Python**: `${CLAUDE_PLUGIN_DATA}/venv` があればそれ(Windows は `venv/Scripts/python.exe`、それ以外は `venv/bin/python`)。無ければシステムの `py`(Windows)/`python3`。Windows では bash でも `py` を使う(`python3` は Microsoft Store のスタブで失敗することがある)。**常に `-B -X utf8` を付ける**(`-B` はバイトコード `__pycache__` をプラグイン側に書かせないため)。

## 2. セットアップ(初回・不足があるとき)

1. `scripts/check_setup.py` を実行する(通信しない)。「データ領域」の表示も確認する。
2. NG があれば結果をそのまま示し、**承認を得てから**次を行う(PyPI へ通信する)。自動では入れない(SessionStart フックは使わない)。
   - `python3 -m venv "${CLAUDE_PLUGIN_DATA}/venv"`(Windows は `py -m venv …`)
   - venv の python で `-m pip install -r "${CLAUDE_PLUGIN_ROOT}/requirements.txt"`
   - Playwright は任意(AGENTS.md §4)。
3. 天文暦 `de421.bsp`(約17MB)は、無い場合の初回実行時に JPL から自動ダウンロードされ、データ領域に保存される。通信なので承認を得る(AGENTS.md §4)。

## 3. 質問と手順の対応

| 聞かれたこと | 従う手順 |
|---|---|
| 適した日と場所(今週末・直近◯日) | AGENTS.md **§11**(材料は今日の `report.html`。今日でなければ §5 のとおり予告して生成する) |
| 1つの夜(明日・今夜・◯日の夜) | AGENTS.md §11 の7(`scripts/asked_night.py --plan`。ページで答えるときは `--map-html <ファイル>` で星空レーダーを付ける) |
| ◯◯の星空・星空ガイドを作って・天の川はいつ見える | AGENTS.md **§10**(シミュレーター付きのガイド) |
| 場所を1つに絞った質問(◯◯の詳細を教えて・◯◯はどう?。おすすめのあとの聞き返しも)をページで答える | AGENTS.md **§10**(シミュレーター付きのガイド。文だけで答えるときの決まりは今までどおり) |
| 今週末の撮影候補をHTMLで | AGENTS.md §11 の6(`scripts/weekend_page.py`。今日のレポートに星空レーダーが無ければ `--map real` で作り直してから) |
| 月の条件だけ知りたい | `scripts/moon_nights.py`(通信なし。AGENTS.md §11 の1) |
| 天体ショーは?・次の満月は何ムーン?・ダイヤモンド富士はいつ? | AGENTS.md §11 の2(`scripts/sky_events.py`・`scripts/diamond_fuji.py --next`。通信なし。知識で日付を答えない) |
| (おすすめを答えるとき、いつも) | `scripts/sky_events.py --topic --night <夜>` の話題を1文だけ添える(AGENTS.md §11 の2。「なし」なら書かない) |
| 天気図の解説を更新したい | AGENTS.md **§12** |

**広く聞かれたら地図、場所を絞って聞かれたら詳細**(2026-12-11): 「おすすめを教えて」などの広い質問は星空レーダー(レポート・週末ページ)、場所を1つに絞った質問は星空シミュレーター(星空ガイド)で答える。

利用者に見せるレポートを `generate_report.py` で作るときは、頼まれていなくても `--map real` を付ける(一覧の横が「星空レーダー」になる。付けないのは「地図なしで」「速く」と言われたときだけ。AGENTS.md §5)。

「山小屋に泊まって」「テント泊で」「登山して」など登山を前提に言われたときだけ `--include-mountaineering` を付ける(登山が必要な地点は、ふだんは一覧に出ない)。
「天の川にこだわらない」「星座」「冬」「明るい星・惑星を見たい」と言われたら `--target stars`(星空・星座モード。出力は `report_stars.html`)を使う(AGENTS.md §5)。

## 4. 通信・長時間の前の予告と承認

**30 秒以上かかる見込みの作業の前に、何をするかと時間の目安を1行で伝え、許可を待たずに実行する**(最初の長いコマンドの直前に1回だけ。途中の実況・内部の事情は書かない。AGENTS.md §5)。目安は AGENTS.md §5「長い作業の前に伝える」の表から引き、自分で見積もらない。探索・レポートの生成は、先に `--estimate`(通信しない)を実行して、その結果の時間を伝える。未実測の作業は「時間の目安はまだ測っていません」と言う。選択肢を出すときは、選択肢ごとに目安を添える。

探索(`explore_hoshibiyori.py`)・`generate_report.py`(Open-Meteo 約220回ほか)・星空ガイドの `--cloud fetch --allow-network`(§10。先に `--estimate`)・天気図の取得(§12、気象庁)は、この予告のあと承認を待たずに、フォアグラウンドで実行して終わるまで待つ(`timeout` 600000。バックグラウンド・Monitor・途中の文は使わない。AGENTS.md §5)。`allowed-tools` には含めていない。

次の前は、**所要時間・通信先・回数・書き込み先(データ領域の絶対パス)**を伝えて承認を得る(AGENTS.md §5・§7)。

- PyPI、JPL。
- **HTTP 429 で中止したら、そのままユーザーに報告する。**1分の上限(`minutely`)はコードが65秒待って取り直す(1回の実行で5回まで)。それ以外の429と回数の上限を超えたときは中止(終了コード2)。別経路・リトライの連打・キャッシュの手作りで回避しない(§7)。

## 5. 守ること

- 星空ガイドは**毎回シミュレーター付き**で作る。**HTML は手で書かない**(§10)。
- **数値・スコア・閾値は自分で書かない・変えない。**数値はスクリプトの出力から取る。既存ロジックを推測で置き換えない(§6 保護領域)。
- 独自の予報(通過時刻の予測など)を書かない(§11・§12)。
- yamabiyori のコードを参照・コピーしない(§3)。

## 6. 回答の書き方

- **根拠**: どの地点・夜・データによるかを示す。
- **取得時刻**: `report.html` の「生成日時」(JST)を添える。`--json-out` の出力を使うときは、出力の取得の時刻 `fetch.oldest_fetched_at` を書く。今日でなければその内容で答えない(§5・§11)。モデルの回(MSM・ECMWF の何時の回か)は出力に無いので書かない(2026-12-07)。
- **不確実性**: 雲量は全天の平均で方角は分からない(§10)。中期見込みの雲量は晴天率の参考で、足切りには使っていない(§11)。ひまわり画像は参考表示で、閾値は暫定(§5)。光害は ALR(日本で未較正の相対指数)で、順位・段階の目安(§11)。候補が無いコースは、出力の理由をそのまま伝え、空欄を埋めない(§11)。
- 出典・免責は、レポートやガイドに含まれるものを省かない。

## 7. 使わないスクリプト(保守・開発用)

ユーザーの明示的な依頼がない限り実行しない。

- リポジトリ直下: `classify_site_darkness.py`、`run_area_classification.py`、`check_external_spots_dedup.py`、`fix_curated_external_prefecture_20260907.py`
- `step2_terrain/precompute_terrain.py`・`step2_terrain/horizon_profile.py`、`step3_light_pollution/`(Black Marble の取得・生成・検証)、`step6_viewpoint_survey/`、`step7_geocoding/`、`step1_astronomy/run_seasonal_verification.py`、`step4_moonlight/run_verification.py`
- `tests/`(プラグイン利用時は実行しない)

## 8. 完了時

成果物(`report.html`・`out/…`)の**保存先を絶対パスで伝える**。共有するときは、まずファイルを直接送る方法を案内する(AGENTS.md §9)。
