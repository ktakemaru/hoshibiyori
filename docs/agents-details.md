# AGENTS.md から移した説明(ホシビヨリ)

`AGENTS.md` の字数を Codex の読み込みの上限(32,768 バイト)より十分に小さく保つため、要るときに読めば足りる説明をここへ移した(2026-12-02。文は言い換えずにそのまま移した。節の番号は `AGENTS.md` のまま)。決まりの正本は `AGENTS.md` で、ここは `AGENTS.md` から指される詳しい説明。

## 第5節「実行」から移したもの

- ひまわりの「雲域の割合」(表示名は「雲域」)は、赤外の明るさの閾値(`himawari_image.py` `HIGH_CLOUD_BRIGHTNESS_THRESHOLD`)から出す参考値で、**閾値は暫定値**(晴れた夜は未較正)。スコア・足切りには使わない。
- `explore_hoshibiyori.py --json-out <ファイル>`: 探索結果を JSON(スキーマ `hoshibiyori-explore/1`、`schemas/hoshibiyori-explore.schema.json`)で書き出す。近日中(`finals`)・見込み(`outlooks`)の候補を全件、閾値・夜・取得の集計・版と commit とともに入れる。終了コード0のときだけ書き(`fetch.status` が `ok`/`partial`)、2のときは書かず既存のファイルにも触れない。通信の量は付けないときと同じ。`--target`・`--astro-grid` と併用できる。
  - `scanned_nights`: 走査した全部の夜(日付順)。`selected`(候補の夜か)・`regime`(選ばれた夜だけ MSM/ECMWF)・`not_selected_reason`(`no_sunset_or_sunrise`/`no_astronomical_darkness`/`no_moon_free_window`/`not_in_top_n`)。スキーマの必須項目。
  - `highlights`(夜ごとの見どころ。レポートの「この時期の見どころ」と同じ値): `by_night["YYYY-MM-DD"]` に時間帯ごとの対象(ID・名前・種類・見える時間帯・最も高い時刻と高度)と今夜は見えない対象、`showers` に流星群(1回だけ)。基準の地点・平らな地平線の目安で、地形・雲は見ていない(`basis`)。`coordinates_unverified: true` の対象は座標を星表と照らしていない。出現数は例年の目安で、注意の文(`caveat`)を必ず添える。暗い時間帯が無い夜は `null`。
  - `highlights.calendar`(夜空の暦。2026-12-16): 走査した夜ごとの、月の条件(`moon`)と、極大の夜が前後 30 日以内の流星群(`showers`。`nights_from_peak` は極大の夜からの日数で前の夜は負、`radiant_start`/`radiant_end` はその夜の値)。**地点・雲によらない**ので、条件を通った地点が 0 の夜にもある。極大の時刻が過ぎた流星群も、前後 30 日の中なら入る(`showers` は実行した時刻より先の極大だけ)。**「活動期間中」と書けるのは `active_text` がある夜だけ**(`active` が true で、極大の夜の前後 3 夜まで。`METEOR_TEXT_NIGHTS`。2026-12-17 の利用者の決定。`active` だけが true の夜には書かない。期間は国際流星機構の 2027 年版で、`step1_astronomy/meteor_showers.json` の `active_from`・`active_to`・`active_source`。2027 年のほかの年は例年の目安)。載っているだけで「活動している」と書かない。`zhr` は極大のときの目安で、その夜の数ではない。
  - `highlights.calendar` の月と惑星(2026-12-17): `moon.rise`・`moon.set`(月の出・入りの時刻と方位。夜は正午〜翌日の正午で数える)、`moon.phase_event`(満月・新月・上弦・下弦の瞬間が入る夜だけ)、`planets`(高度 20 度以上で見える惑星と時間帯)、`moon_conjunctions`(月との離角が 5 度以内の惑星・すばる・1等星。いちばん近づく時刻・離角・その高度)。日付と時刻の事実だけで、地点選び・順位には使わない。平らな地平線の計算なので、高度の低いもの(`alt_deg` が数度)は山や建物に隠れることがある。惑星と接近は、太陽の高度が -6 度より低い間だけを見る(宵の明星が暗くなり切る前に沈むため)。スーパームーンなどの呼び名・旧暦の行事・月食は入れていない。値の定数は `sky_highlights.py` の `MOON_NEAR_DEG`・`PLANET_MIN_ALT_DEG`・`SKY_SUN_MAX_ALT_DEG`(どれも仮の値)。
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

## 地点の行き方の区分(2026-12-16)

`stargazing_spots.json` の地点の `access`(理由は `access_note`)。決まりは `site_access.py`。

- `car`(車で行ける)・`short_walk`(駐車場やバス停から歩いて短時間)・`mountaineering`(登山が必要)・`excluded`(星空の観察地として不自然な名前)。**欄の無い地点は「分かっていない」で、今までどおり一覧に出る。** `car` と `short_walk` は、まだどの地点にも付けていない。
- `mountaineering` は、ふだんの探索・レポート・星空レーダー・週末ページ・`--json-out` の上位の一覧に出さない。`--include-mountaineering` を付けたときだけ出し、「登山が必要(一般向けではありません)」を添える。週末ページは、引数を付けて作ったレポートを読む。
- `excluded` は、引数を付けても出さない。名前の語の一覧は `site_access.py` の `UNNATURAL_NAME_WORDS`(「展望」「見晴」を含む名前と、`NAME_KEPT` の地点は除かない)。
- 雲・光害・方角の判定と点数は全部の地点で今までどおり計算し、並べる前に外す。`--json-out` の聞かれた夜では、条件を通った登山の地点を `mountaineering_sites` に分けて残すので、保存した JSON があれば探索し直さずに `asked_night.py --include-mountaineering` で見られる。
- 1 か所を名指しした星空ガイド(`make_sky_guide.py --spot`)は、区分によらず作れる。
- **冬山の注意**(2026-12-17): `mountaineering` の地点は、その夜が 11〜5 月(仮の値。`site_access.WINTER_MONTHS`)なら「冬山です。雪山の装備と経験が無い場合は行かないでください」をカード・地図・画面に添える。`--json-out` では候補と聞かれた夜の地点の `winter_note`。
- **冬は出さない地点**(2026-12-17。利用者の決定): 地点のデータに `hide_in_winter` の印がある地点(富士山頂だけ)は、その夜が冬山の月(`WINTER_MONTHS`)なら、`--include-mountaineering` を付けても一覧に出さない(`mountaineering_sites` にも入れない。`site_access.access_on`)。点数の計算は変えない。`--json-out` では `site_index` の `hide_in_winter`。宝永山山頂と富士山五合目は冬も出す。
- **冬に道路・乗り物が止まる地点**(2026-12-17 夜。利用者の決定): 地点のデータに `closed_period`(`from`・`to` は MM-DD、両端を含む。理由・出典の URL・確かめた日つき。年によって日が前後する)がある地点(乗鞍畳平 11/1〜5/14、上高地 11/16〜4/16、立山室堂平・立山弥陀ヶ原・ホテル立山 12/1〜4/14)は、その期間の夜は `hide_in_winter` と同じく、どの一覧にも出さない。`--json-out` では `site_index` の `closed_period`。2026-12-18 に乗鞍岳スカイライン(平湯峠) 11/24〜4/8、志賀高原(渋峠)・草津白根山火口展望台 11/11〜4/21、野反湖 11/25〜4/21、栂池自然園 10/26〜6/5 を足した(平湯峠は注意の文をやめて外す側へ)。乗鞍高原・横手山ドライブイン・日光白根山ロープウェイ山頂駅は外さない。
- **地点ごとの注意**(2026-12-17): 地点のデータの `site_note`(例: 冬の通行止め)。区分の有無・季節によらず、その地点を出すときにいつも添える。`--json-out` では `site_index`・候補・聞かれた夜の地点の `site_note`。答えでも、`winter_note`・`site_note` がある地点をすすめるときは、その文を添える。
- 区分を足すのは、今あるデータか利用者の指示ではっきり分かる地点だけ。標高だけで決めない。
