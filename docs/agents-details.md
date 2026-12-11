# AGENTS.md から移した説明(ホシビヨリ)

`AGENTS.md` の字数を Codex の読み込みの上限(32,768 バイト)より十分に小さく保つため、要るときに読めば足りる説明をここへ移した(2026-12-02。文は言い換えずにそのまま移した。節の番号は `AGENTS.md` のまま)。決まりの正本は `AGENTS.md` で、ここは `AGENTS.md` から指される詳しい説明。

## 第5節「実行」から移したもの

- ひまわりの「雲域の割合」(表示名は「雲域」)は、赤外の明るさの閾値(`himawari_image.py` `HIGH_CLOUD_BRIGHTNESS_THRESHOLD`)から出す参考値で、**閾値は暫定値**(晴れた夜は未較正)。スコア・足切りには使わない。
- `explore_hoshibiyori.py --json-out <ファイル>`: 探索結果を JSON(スキーマ `hoshibiyori-explore/1`、`schemas/hoshibiyori-explore.schema.json`)で書き出す。近日中(`finals`)・見込み(`outlooks`)の候補を全件、閾値・夜・取得の集計・版と commit とともに入れる。終了コード0のときだけ書き(`fetch.status` が `ok`/`partial`)、2のときは書かず既存のファイルにも触れない。通信の量は付けないときと同じ。`--target`・`--astro-grid` と併用できる。
  - `scanned_nights`: 走査した全部の夜(日付順)。`selected`(候補の夜か)・`regime`(選ばれた夜だけ MSM/ECMWF)・`not_selected_reason`(`no_sunset_or_sunrise`/`no_astronomical_darkness`/`no_moon_free_window`/`not_in_top_n`)。スキーマの必須項目。
  - `highlights`(夜ごとの見どころ。レポートの「この時期の見どころ」と同じ値): `by_night["YYYY-MM-DD"]` に時間帯ごとの対象(ID・名前・種類・見える時間帯・最も高い時刻と高度)と今夜は見えない対象、`showers` に流星群(1回だけ)。基準の地点・平らな地平線の目安で、地形・雲は見ていない(`basis`)。`coordinates_unverified: true` の対象は座標を星表と照らしていない。出現数は例年の目安で、注意の文(`caveat`)を必ず添える。暗い時間帯が無い夜は `null`。
  - `site_id`(候補・一覧)と `site_index`(全地点の一覧: `site_id`・名前・`label`[見分けるための言い方]・市町村・緯度経度・主軸か参考か・リフト要・`origin`[出どころ。候補の `origin` と同じ値]): 同じ名前の地点が37組あるので、地点は名前でなく `site_id` で見分ける。
- `explore_hoshibiyori.py --nights 2026-11-28,2026-11-29`(夜の始まりの日付): 候補の上位6夜に入らない夜も雲量を調べ、`--json-out` の `requested_nights[]` と画面の数行に出す(候補の一覧・順位・`finals`・`outlooks` は変わらない。スコアは出さない)。地点の `night_rank` はその夜の中の順位(`passed` だけ、`group` ごと。星空・星座モードはどの夜も `outlooks` と同じ「ALR が小さい→月の影響が小さい時間が長い順」で、MSM の夜の `finals` とは違うことがある。天の川モードはスコア順で、MSM の夜は `finals`、ECMWF の夜は `outlooks` の式)。**通信は増えない**(その回の通常の探索が取ったセルと期限内の保存だけを読む。取っていないセルの地点は `not_examined`)。「調べていない」(`window_kind: none`・`status: not_examined`)と「条件を通らなかった」(`status: failed`)を混ぜて答えない。`window_kind: dark` の夜は月が出ている(`moon` を添える)。その夜の `passed` は月を条件にしていない。`forecast_regime: ECMWF` の雲量は目安。`cloud_all`(2026-12-07 追加)は、その夜に雲を調べた全部の地点(`not_examined` でない地点。雲・光害・方角で落ちた地点も入る)の `site_id` → 夜の窓の平均の視界遮蔽雲量(小数 1 桁)で、ビヨリコンシェルの地図の雲の元。答えの地点は今までどおり `sites` から取る。
- 薄明・月の時刻は既定で0.25度格子(ECMWFと同じ)の代表点で計算し、`<データ領域>/step1_astronomy/astro_cache/`(git管理外)に保存して次の実行から読むだけにする(本人の決定、2026-11-13。地点ごとの計算との差は薄明で1分未満)。地点ごとの従来の計算に戻すのは `--astro-grid site`(explore・generate_report 共通。保存は読まない・書かない)。先に計算しておくのは `py -X utf8 scripts/warm_astro_cache.py --days 30`(通信しない)。
- 「空の開け具合」(`sky_openness`)と「冬の天の川の帯」(`winter_milky_way`)は参考の情報で、順位・足切りには使っていない。「ECMWFだけの予報(目安)」の印の付いた夜は、雲量で足切りしていない。

## 第11節の6(週末ページ)から移したもの

   - 天気の概況は `weather_map_commentary.json`(schema /2、第12節)だけが情報源で、週末ページ側では書かない。有効(12時間以内・画像3枚が実在)かつレポートの天気図と取得時刻・画像が一致するときだけ本文と3枚の図を出し、それ以外は「天気図の解説は未更新のため表示していません」の一行(終了コード0)になる。②で第12節の更新をしてから実行する。
   - `verdict` の地点名・時刻(HH:MM)・件数・N時間・%・km・空の明るさは、レポートの候補データと機械照合され、食い違えば終了コード5。数値はスクリプト/`report_courses.py` の出力から取る。旧 `/1` の `weather` 欄は無視して警告する。
   - 解説は、公式の天気図・衛星画像の説明にとどめ、独自の予報(通過時刻の予測など)を書かない。解説の数値は `weekend_page.py` / `report_courses.py` の出力から取る(自分で書かない)。
   - 「アクセス要確認」の注記は `access_check_notes.json`(確認済みの事実ではない)。追加はユーザーが指示したときだけ。

## 第12節「天気図の解説を更新するとき」から移したもの

レポートの地上天気図の解説は `weather_map_commentary.json`(リポジトリ直下、git管理外)から読む。schema `/2`・`based_on` から生成時刻まで12時間以内・`images` の3枚が実在、の3つが揃うときだけ表示し、そのときは気象庁へ取得に行かず、`images` の画像(解説の元にした図)を使う。揃わない場合(超過・未来・無い・壊れている・`/1`・画像が無い)は、従来どおり取得して画像だけを出し、解説は表示しない。
1. 天気図を取得する(`step5_cloud_forecast/jma_weather_map.py` を実行。`weather_map_cache/fetched_at.txt` に取得時刻が入る。気象庁へ通信する。第5節のとおり予告して、承認を待たずに実行する)
2. 取得した画像を見て、実況と+24h/+48hの高低気圧・前線の配置を事実として書く
3. 次の形で保存する。`images` は読んだ画像のパス(リポジトリ直下からの相対。絶対パスや `..` は無効、シンボリックリンクで外へ出るものも無効)
   `{"schema": "hoshibiyori-weathermap-commentary/2", "based_on": "<取得時刻 JST・タイムゾーン付き>", "text": "…", "images": {"now": "step5_cloud_forecast/weather_map_cache/….png", "plus24h": "…", "plus48h": "…"}}`
4. レポートを生成する
- 解説は公式の天気図の説明にとどめ、独自の予報(通過時刻の予測など)は書かない。

## 1日の上限の案内(第7節。2026-12-12)

- Open-Meteo の1日の上限(429 の `reason` の種類が `daily`)で止まったとき、画面の中止の文の後ろに「提供元の1日の区切りはUTCの0時(日本時間の9時ごろ)です。それを過ぎてから試してください」を足す(`step5_cloud_forecast/grid_cache.py` の `DAILY_LIMIT_NOTE`)。1分・1時間の上限・種類不明のときの文は変えない。止まり方・終了コード(2)・待ち方は今までと同じ。
- 利用者への答えには「明日また試してください」ではなく「日本時間の9時ごろを過ぎてから試してください」と書く。提供元の1日の区切りが日本時間の0時ではないため(「明日」だと、日本時間の0時を過ぎればよいと読める)。
- 「日本時間の9時ごろ」は**見込み**。UTC の0時で区切られるという前提で書いており、提供元の文書は確かめていない。
- その日は取り直さない(第7節のとおり。手で再実行を重ねない・別経路で回避しない)。
