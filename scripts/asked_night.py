"""1つの夜を聞かれたとき(「明日のおすすめ」「今夜はどう?」「29日の夜は?」)に、保存済みの探索の JSON で答えてよいかと、
その夜が候補に無い理由の1文を出す(通信しない・計算しない・書かない)。2026-11-29 追加(AGENTS.md 第11節の7)。

使い方:
    py -X utf8 scripts/asked_night.py --night 2026-11-29                 # 既定: <データ領域>/out/explore_milkyway.json
    py -X utf8 scripts/asked_night.py --night 2026-11-29 --target stars  # <データ領域>/out/explore_stars.json
    py -X utf8 scripts/asked_night.py --night 2026-11-29 --json out/x.json

出力は3行。1行目「判定: 使える|探索が要る|調べられない」、2行目「理由: <1文>」(言うことが無ければ「理由: なし」)、
3行目「保存先: <JSON の絶対パス>」(探索の `--json-out` にはこのパスを渡す。読む所と書く所をそろえるため)。
終了コード: 0=保存で答えてよい / 3=`--nights` つきの探索が要る(保存が無い・期限切れ・その夜を調べていない) /
            4=探索しても調べられない夜(走査する夜の外・予報の範囲の外・暗い時間帯が無い)。

- 理由は JSON の `requested_nights`(先に見る)・`scanned_nights`・`nights`・`finals`/`outlooks` だけから作る。
  データに理由が無いときは理由を作らず「…は <日付> の夜を調べていません」とだけ言う。
- 「期限内」は、その夜の予報の区分(MSM/ECMWF)の雲量の保存の期限(`grid_cache.CACHE_TTL_SEC`)を、JSON の
  `generated_at` からの経過に当てはめて決める(仮の決まり、2026-11-29。変えるときは `is_fresh` の1か所)。

`--plan`(2026-11-29 追加、docs/asked-night-flow.md): どのモードで調べるか・次にすること・予告の1行までを出し、
いつも終了コード0で終わる(次にすることは「次:」の行で読む。0 以外の終了コードは道具の画面で「失敗」に見えるため)。通信しない。
    py -X utf8 scripts/asked_night.py --night 2026-11-30 --plan                   # モードはその夜で決める
    py -X utf8 scripts/asked_night.py --night 2026-11-30 --plan --want-milkyway   # 天の川を撮りたいと言われたとき
- `--target` を付けなければ、その夜の暗い時間帯(天文薄明の間)に銀河中心が地平線(0°)より上に出るかを、基準の石廊崎と
  全地点の東西南北の端(計5地点)で、探索の聞かれた夜と同じ関数(requested_nights の15分刻みの軌跡と、地形データの無い
  地点の 0° の判定)で計算する。どこでも出なければ星空・星座モードにし、答えに入れる1文を出す。新しい閾値は作らない。
- 天の川モードの保存で、その夜に条件を通った地点が0なら、星空・星座モードに切り替える(利用者に聞かない)。
- `--want-milkyway`: 見えない夜なら、次に見える夜の範囲も出す(暗い時間帯だけで見る。月の明かりは考えない)。
- 予告の時間は、選んだモードの `explore_hoshibiyori.py --estimate --target <モード>` と同じ計算の4行目の最初の「約○分」。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "step5_cloud_forecast"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
import site_access  # noqa: E402
from hb_paths import DATA_ROOT  # noqa: E402

JST = timezone(timedelta(hours=9))
DEFAULT_JSON = "out/explore_{target}.json"   # 探索の JSON の保存先(仮の決まり、2026-11-29。データ領域からの相対)
MORNING_END_HOUR = 11                        # これより前に作った同じ日の探索を「今朝の探索」と呼ぶ

USE, NEED_EXPLORE, CANNOT = "使える", "探索が要る", "調べられない"
EXIT = {USE: 0, NEED_EXPLORE: 3, CANNOT: 4}

# 理由のコード → 文の部品(コードはスキーマ hoshibiyori-explore/1 の値)。後ろに「らず」か「っていませんが」を付ける
NOT_SELECTED = {
    "not_in_top_n": "月の条件で上位{top}夜に入",
    "no_moon_free_window": "月の無い暗い時間帯が無いため候補の夜に入",
    "no_astronomical_darkness": "暗い時間帯が無いため候補の夜に入",
    "no_sunset_or_sunrise": "日の入りか日の出が無いため候補の夜に入",
}
NONE_REASON = {
    "out_of_scanned_range": "探索する{scan}夜の外のため",
    "out_of_forecast_range": "雲の予報の範囲の外のため",
    "reference_forecast_not_fetched": "基準の地点の予報をその回に取っていないため",
    "no_astronomical_darkness": "暗い時間帯が無いため",
    "no_sunset_or_sunrise": "日の入りか日の出が無いため",
}
PERMANENT = {"out_of_scanned_range", "out_of_forecast_range", "no_astronomical_darkness", "no_sunset_or_sunrise"}  # その回の時点で、探索しても調べられない(期限内の保存のときだけ「調べられない」にする)


def md(d: date) -> str:
    return f"{d.month}/{d.day}"


def run_label(data: dict, now: datetime) -> str:
    """「今朝の探索」「今日の探索」「昨日の探索」「11/27 の探索」。作った時刻が分からなければ「保存した探索」。"""
    try:
        made = datetime.fromisoformat(data["generated_at"]).astimezone(JST)
    except (KeyError, TypeError, ValueError):
        return "保存した探索"
    today = now.astimezone(JST).date()
    if made.date() == today:
        return "今朝の探索" if made.hour < MORNING_END_HOUR else "今日の探索"
    if made.date() == today - timedelta(days=1):
        return "昨日の探索"
    return f"{md(made.date())} の探索"


def _find(items, night: date) -> dict | None:
    for item in items or []:
        if isinstance(item, dict) and item.get("night_date") == night.isoformat():
            return item
    return None


def _has_candidates(data: dict, night: date) -> bool:
    return any(_find([c], night) for c in (data.get("finals") or []) + (data.get("outlooks") or []))


def regime_of(data: dict, night: date) -> str | None:
    req = _find(data.get("requested_nights"), night) or {}
    scan = _find(data.get("scanned_nights"), night) or {}
    return req.get("forecast_regime") or req.get("regime") or scan.get("regime")


def is_fresh(data: dict, night: date, now: datetime) -> bool:
    """JSON を作ってからの経過が、その夜の予報の区分の雲量の保存の期限以内か(区分が分からなければ短いほう)。"""
    from grid_cache import CACHE_TTL_SEC
    from cloud_forecast import ECMWF_MODEL, MSM_MODEL
    try:
        made = datetime.fromisoformat(data["generated_at"])
    except (KeyError, TypeError, ValueError):
        return False
    if made.tzinfo is None:
        return False
    ttl = {"MSM": CACHE_TTL_SEC[MSM_MODEL], "ECMWF": CACHE_TTL_SEC[ECMWF_MODEL]}.get(
        regime_of(data, night) or "", min(CACHE_TTL_SEC.values()))
    age = (now - made).total_seconds()
    return 0 <= age <= ttl


def assess(data: dict | None, night: date, now: datetime) -> tuple[str, str | None]:
    """(判定, 理由の1文 または None)。data が None なら保存が無い。"""
    if data is None:
        return NEED_EXPLORE, None
    label = run_label(data, now)
    th = data.get("thresholds") or {}
    top, scan_n = th.get("num_candidate_nights"), th.get("num_nights_to_scan")
    d = md(night)
    bare = f"{label}は {d} の夜を調べていません。"
    fresh = is_fresh(data, night, now)

    req = _find(data.get("requested_nights"), night)
    scan = _find(data.get("scanned_nights"), night)
    not_sel = (req or scan or {}).get("not_selected_reason")
    selected = (req or scan or {}).get("selected")
    why_not = NOT_SELECTED.get(not_sel or "")
    if why_not and "{top}" in why_not and not top:
        why_not = None                       # 上位の夜の数が分からないときは理由を作らない

    if req is not None:                      # 聞かれた夜として調べた結果を先に見る(上位に入らなくても雲を調べてある)
        kind = req.get("window_kind")
        if kind in ("moon_free", "dark"):
            verdict = USE if fresh else NEED_EXPLORE
            if selected:
                return verdict, None
            if why_not:
                return verdict, f"{d} の夜は{why_not.format(top=top)}っていませんが、聞かれた夜として雲を調べてあります。"
            return verdict, None
        code = req.get("none_reason")
        part = NONE_REASON.get(code or "")
        if part and "{scan}" in part:
            part = part.format(scan=scan_n) if scan_n else None
        if part:
            verdict = CANNOT if code in PERMANENT and fresh else NEED_EXPLORE
            return verdict, f"{label}では、{d} の夜は{part}、雲を調べていません。"
        return NEED_EXPLORE, bare

    if scan is not None:
        if selected:
            verdict = USE if fresh else NEED_EXPLORE
            if not _has_candidates(data, night):
                return verdict, f"{label}では、{d} の夜は候補の夜でしたが、条件を通った地点はありませんでした。"
            return verdict, None
        if why_not:
            verdict = CANNOT if not_sel in PERMANENT and fresh else NEED_EXPLORE
            return verdict, f"{label}では、{d} の夜は{why_not.format(top=top)}らず、雲を調べていません。"
        return NEED_EXPLORE, bare
    return NEED_EXPLORE, bare


def load(path: Path, include_mountaineering: bool = False) -> dict | None:
    """探索の JSON を読む。一覧に出さない地点(site_access.py。2026-12-16)は、ここで外す(どの使い道でも同じ)。
    include_mountaineering なら登山が必要な地点も入れる(探索し直さない。JSON に分けて残してある)。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(data, dict) and str(data.get("schema", "")).startswith("hoshibiyori-explore/")):
        return None
    for req in data.get("requested_nights") or []:
        if isinstance(req, dict) and (req.get("sites") or req.get("mountaineering_sites")):
            req["sites"] = site_access.night_records(req, include_mountaineering)
    for key in ("finals", "outlooks"):
        if data.get(key):
            data[key] = [c for c in data[key] if not isinstance(c, dict) or site_access.is_listed(c.get("access"), include_mountaineering)]
    return data


# ---- --plan(どのモードで調べるか。2026-11-29) ----

SEASON_SENTENCE = "今の時期は天の川の中心が見えないので、冬の星座や惑星で探しました。"
UNMEASURED_TIME = "時間の目安はまだ測っていません"
NEXT_SCAN_DAYS = 400      # 次に見える夜を探す長さ(1年と少し)
NEXT_STEPS_DAYS = (28, 7, 1)  # 基準の地点で、この刻みで細かくしながら境を探す(見えない時期は約8週・見える時期は約10か月続くため、28日で飛び越さない)
EDGE_MARGIN_DAYS = 3      # 端の地点は基準より1〜2日早く・遅く見えることがある(2027年1月・11月で確かめた)ので、境の前後3日を5地点で確かめる
EPHEMERIS_REL = "step1_astronomy/de421.bsp"
MODE_LABEL = {"milkyway": "天の川モード", "stars": "星空・星座モード"}
_SUBDIRS = ("step1_astronomy", "step2_terrain", "step3_light_pollution", "step4_moonlight", "step5_cloud_forecast")


class PlanError(Exception):
    pass


def _explore():
    for p in (ROOT, *(ROOT / s for s in _SUBDIRS)):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import explore_hoshibiyori as ex
    return ex


class Sky:
    """暦と地点(基準の石廊崎と、全地点の東西南北の端)。探索の聞かれた夜と同じ関数で銀河中心の高さを見る。"""

    def __init__(self):
        ex = _explore()
        import requested_nights as rn
        from hb_paths import ephemeris_load
        path = DATA_ROOT / EPHEMERIS_REL
        if not path.exists():
            raise PlanError(f"天文暦 {EPHEMERIS_REL} がありません(自動ダウンロード=通信はしません。先に用意してください)")
        self.ex, self.rn = ex, rn
        self.ts = ephemeris_load.timescale()
        self.eph = ephemeris_load(str(path))
        sites = ex.load_candidate_sites()
        self.ref = next(s for s in sites if s["name"] == "石廊崎")
        self.points = [self.ref]
        for e in (min(sites, key=lambda s: s["lat"]), max(sites, key=lambda s: s["lat"]),
                  min(sites, key=lambda s: s["lon"]), max(sites, key=lambda s: s["lon"])):
            if all(e is not p for p in self.points):
                self.points.append(e)
        self.target = ex.get_target(ex.TARGET_ID)

    def up_times(self, site: dict, night: date) -> list[datetime]:
        """その夜の暗い時間帯(天文薄明の間)のうち、銀河中心が 0° より上にある15分刻みの時刻(地形データの無い地点と同じ判定)。"""
        start, end = self.rn._site_window(self.ex, self.ts, self.eph, site, night, self.rn.WINDOW_DARK, None)
        if start is None:
            return []
        times, _t = self.ex._sample_times(self.ts, start, end, self.rn.TRACK_INTERVAL_MIN)
        track = self.rn._track(self.ex, self.ts, self.eph, site, self.target, start, end)
        return [t for t, p in zip(times, track) if self.rn._direction_ok(self.ex, [p], None, False)]

    def visible_ref(self, night: date) -> bool:
        return bool(self.up_times(self.ref, night))

    def visible(self, night: date) -> bool:
        return any(self.up_times(p, night) for p in self.points)

    def _advance(self, d: date, last: date, while_visible: bool) -> date:
        """基準の地点で、見える(while_visible)/見えない夜が続くあいだ、28日・7日・1日の刻みで進めた最後の夜。"""
        for step in NEXT_STEPS_DAYS:
            nxt = d + timedelta(days=step)
            while nxt <= last and self.visible_ref(nxt) == while_visible:
                d, nxt = nxt, nxt + timedelta(days=step)
        return d

    def next_range(self, night: date) -> tuple[date, date] | None:
        """night より後で最初に見える夜と、そこから続けて見える最後の夜(5地点のどこかで見える夜)。
        基準の地点で刻みを細かくしながら境を探し、境の前後 EDGE_MARGIN_DAYS 日だけ5地点で確かめる(計算を数秒にとどめる)。"""
        last = night + timedelta(days=NEXT_SCAN_DAYS)
        one = timedelta(days=1)
        ref_first = self._advance(night, last, while_visible=False) + one
        if ref_first > last:
            return None
        first = ref_first
        for k in range(EDGE_MARGIN_DAYS, 0, -1):
            if ref_first - timedelta(days=k) > night and self.visible(ref_first - timedelta(days=k)):
                first = ref_first - timedelta(days=k)
                break
        end = self._advance(ref_first, last, while_visible=True)
        for _ in range(EDGE_MARGIN_DAYS):
            if end + one > last or not self.visible(end + one):
                break
            end += one
        return first, end

    def next_sentence(self, night: date) -> str:
        head = f"天の川の中心は、{md(night)} の夜は暗い時間帯に地平線より上に出ません。"
        rng = self.next_range(night)
        if rng is None:
            return head + f"{NEXT_SCAN_DAYS}日先までに見える夜はありません。"
        first, end = rng
        site, times = next((p, t) for p, t in ((p, self.up_times(p, first)) for p in self.points) if t)
        when = "宵" if times[0].hour >= 12 else "明け方"
        span = f"{times[0]:%H:%M}〜{times[-1]:%H:%M}" if len(times) > 1 else f"{times[0]:%H:%M}"
        return (head + f"次に見えるのは {first.year}/{md(first)} の夜({when}の {span}ごろ、{site['name']})から"
                f" {end.year}/{md(end)} の夜ごろまでです(暗い時間帯で見ていて、月の明かりは考えていません)。")


def estimate_time(target: str) -> str | None:
    """`explore_hoshibiyori.py --estimate --target <target>` の4行目「時間の目安:」の最初の「約○分」(または「約○秒」)。
    未実測なら None。同じ関数(time_estimates.cache_state・estimate_lines)を呼ぶだけで、通信も計算もしない。"""
    import re
    ex = _explore()
    import time_estimates as te
    sites = ex.load_candidate_sites()
    ref = next(s for s in sites if s["name"] == "石廊崎")
    state = te.cache_state(ex, "explore", sites, ref, astro_cache_dir=ex.ASTRO_CACHE_DIR)
    line = te.estimate_lines("explore", target, sites, state)[3]
    m = re.match(r"時間の目安: (約\d+(?:分|秒))", line)
    return m.group(1) if m else None


def site_count() -> int:
    return len(_explore().load_candidate_sites())


def passed_count(data: dict | None, night: date) -> int | None:
    """その夜に条件を通った地点の数。聞かれた夜の結果(requested_nights)を先に見る。分からなければ None。"""
    if data is None:
        return None
    req = _find(data.get("requested_nights"), night)
    if req is not None:
        return sum(1 for s in req.get("sites") or [] if isinstance(s, dict) and s.get("status") == "passed")
    scan = _find(data.get("scanned_nights"), night)
    if scan is not None and scan.get("selected"):
        return sum(1 for c in (data.get("finals") or []) + (data.get("outlooks") or []) if _find([c], night))
    return None


def plan(night: date, target: str | None, want_milkyway: bool, json_path: Path | None, now: datetime,
         sky_factory=Sky, estimate=estimate_time, count=site_count,
         include_mountaineering: bool = False) -> list[str]:
    """--plan の出力の行(docs/asked-night-flow.md の表のとおり)。"""
    gc, sentence, next_line, mode = "調べていない", None, None, target
    if target is None or want_milkyway:
        sky = sky_factory()
        visible = sky.visible(night)
        gc = "見える" if visible else "見えない"
        if mode is None:
            mode = "milkyway" if visible else "stars"
        if not visible:
            sentence = SEASON_SENTENCE if mode == "stars" else None
            if want_milkyway:
                next_line = sky.next_sentence(night)

    first_mode = mode

    def path_of(m: str) -> Path:          # --json は最初に決めたモードの JSON にだけ使う
        if json_path is not None and m == first_mode:
            return json_path.resolve()
        return (DATA_ROOT / DEFAULT_JSON.format(target=m)).resolve()

    data = load(path_of(mode), include_mountaineering)
    verdict, reason = assess(data, night, now)
    passed = passed_count(data, night) if verdict == USE else None
    switched = mode == "milkyway" and verdict == USE and passed == 0
    if switched:                       # 天の川モードで通った地点が無い → 利用者に聞かず星空・星座モードへ
        mode = "stars"
        data = load(path_of(mode), include_mountaineering)
        verdict, reason = assess(data, night, now)
        passed = passed_count(data, night) if verdict == USE else None

    notice = None
    if verdict == NEED_EXPLORE:
        t = estimate(mode)
        what = "星空・星座モードで調べ直します。" if switched else f"全{count()}地点の雲を調べます。"
        notice = what + (f"{t}かかります。" if t else f"{UNMEASURED_TIME}。")
    return [
        f"モード: {mode}({MODE_LABEL[mode]})",
        f"天の川の中心: {gc}",
        f"切り替え: {'天の川モードで条件を通った地点が無いため、星空・星座モードにした' if switched else 'なし'}",
        f"一文: {sentence or 'なし'}",
        f"次に見える: {next_line or 'なし'}",
        f"判定: {verdict}",
        f"理由: {reason or 'なし'}",
        f"通った地点: {passed if passed is not None else 'なし'}",
        f"次: {ACTION[verdict]}",
        f"予告: {notice or 'なし'}",
        f"保存先: {path_of(mode)}",
    ]


ACTION = {USE: "答える", NEED_EXPLORE: "探索する", CANNOT: "調べられないと答える"}


def main(argv: list[str] | None = None, now: datetime | None = None, **plan_kw) -> int:
    ap = argparse.ArgumentParser(description="保存した探索の JSON で、聞かれた夜に答えてよいかと、候補に無い理由の1文を出す(通信しない)")
    ap.add_argument("--night", required=True, type=date.fromisoformat, help="夜の始まりの日付(YYYY-MM-DD)")
    ap.add_argument("--target", choices=("milkyway", "stars"), default=None,
                    help="既定 milkyway。--plan では、付けなければその夜に銀河中心が見えるかで決める")
    ap.add_argument("--json", type=Path, help=f"探索の JSON(既定: <データ領域>/{DEFAULT_JSON})")
    ap.add_argument("--plan", action="store_true",
                    help="モード・次にすること・予告の1行まで出す(いつも終了コード0。docs/asked-night-flow.md)")
    ap.add_argument("--want-milkyway", action="store_true",
                    help="--plan で、天の川を撮りたいと言われたとき。見えない夜なら次に見える夜の範囲も出す")
    ap.add_argument("--map-html", type=Path, metavar="FILE",
                    help="判定が「使える」なら、その夜の星空レーダー(地図だけの HTML)を FILE に書く(2026-12-12。地図の雲を取るので"
                         "通信する。docs/asked-night-flow.md)。付けなければ今までと同じ")
    site_access.add_access_argument(ap)
    args = ap.parse_args(argv)
    now = now or datetime.now(JST)
    view = {"include_mountaineering": True} if args.include_mountaineering else {}
    if args.plan:
        try:
            lines = plan(args.night, args.target, args.want_milkyway, args.json, now, **view, **plan_kw)
        except PlanError as e:
            print(f"[エラー] {e}", file=sys.stderr)
            return 1
        print("\n".join(lines))
        if args.map_html is not None:
            got = dict(x.split(": ", 1) for x in lines)
            write_map(args.night, got["判定"], Path(got["保存先"]), args.map_html, **view)
        return 0
    path = args.json or (DATA_ROOT / DEFAULT_JSON.format(target=args.target or "milkyway"))
    verdict, sentence = assess(load(path, **view), args.night, now)
    print(f"判定: {verdict}")
    print(f"理由: {sentence or 'なし'}")
    print(f"保存先: {path.resolve()}")
    if args.map_html is not None:
        write_map(args.night, verdict, path, args.map_html, **view)
    return EXIT[verdict]


def write_map(night: date, verdict: str, json_path: Path, out: Path, cache=None,
              include_mountaineering: bool = False) -> bool:
    """--map-html(2026-12-12): 判定が「使える」ときだけ、その夜の星空レーダーを out に書き、「地図:」の 1 行を出す。
    地図の雲の取得の 1 行は標準エラーへ。終了コードは変えない(地図を作れなくても、答えは文でできる)。
    先の夜を雲で選んだときだけ、続けて「答えの一覧の順(地図の番号): 1 地点 / 2 地点 …」の 1 行(order_line)を出す。"""
    if verdict != USE:
        print("地図: 作っていません(この夜の保存がまだ使えません。探索のあとに、もう一度実行してください)")
        return False
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.append(here)
    import asked_night_map as anm
    from cloud_forecast import OpenMeteoDailyLimitError
    if cache is None:
        from grid_cache import GridCloudCache
        cache = GridCloudCache()
    order: dict = {}
    page, line = anm.render_page(load(json_path, include_mountaineering), night, cache, stop_errors=(OpenMeteoDailyLimitError,), order=order)
    if page is None:
        print(line)
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(line, file=sys.stderr)
    print(f"地図: {out.resolve()}")
    if "names" in order:        # 2026-12-12 昼(利用者の決定 2): 先の夜を雲で選んだときだけ。答えの一覧はこの順(地図の番号)で書く
        print(order_line(order["names"]))
    return True


ORDER_EMPTY = "答えの一覧の順(地図の番号): なし(雲が少ない地点がありません。条件を通った地点が無いと答える)"


def order_line(names: list) -> str:
    """先の夜を雲で選んだときの「答えの一覧の順」の 1 行(2026-12-12 昼)。3 晩先までの夜は出さない(night_rank の順のまま)。"""
    if not names:
        return ORDER_EMPTY
    return "答えの一覧の順(地図の番号): " + " / ".join(f"{i} {n}" for i, n in enumerate(names, 1))


if __name__ == "__main__":
    sys.exit(main())
