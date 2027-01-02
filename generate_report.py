"""hoshibiyori 探索モード結果のHTML Webレポート生成。

explore_hoshibiyori.pyの各ステージ関数をそのまま再利用し、印刷・共有向けの
3段構成レポート(report.html)を出力する。実行のたびに同じファイルを上書きする。

段構成:
  1段目(概況): 直近14夜の月齢タイムライン(月相アイコン+無月時間帯の長さ)と、
    期間全体の天気傾向を1〜2文で要約したヘッダー。
  2段目(直近・行動用): MSM(精密予報)圏内の候補を「気軽コース」(東京から概ね
    車で4〜5時間圏内の直線距離、離島・登山を要する地点を除く)と「硬派コース」
    (距離・アクセス方法を問わず条件だけで見たTOP10)の2本立てでスコア順に
    カード表示する。首都圏居住者が大半を占めるユーザー層にとって、佐渡・
    八丈島など好条件だが遠方の地点ばかりが上位を占めると実用性が低いという
    フィードバックを受けて2本立てにした(2026-09-06)。
    各カードに対応する番号ピンを、緯度経度を単純な線形変換で配置した
    模式図(SVG、実座標の地図ではない)上に表示する。ピンからは実際の
    Google Maps(https://www.google.com/maps?q=lat,lon)を新規タブで開ける。
  3段目(ECMWF圏内・計画用): 日付を横軸にしたカレンダー形式で、各夜の月齢・
    最有力候補地・「晴れれば◯時〜◯時にチャンス」を表示する。

地図タイル(Google Maps等)そのものはArtifact/ブラウザのCSP制約と無関係に
このファイルでも意図的に埋め込んでいない(stargazing_atlas.htmlと同じ方針)。
理由は実座標地図を描くには正確な海岸線データが必要で誤った地図を描画する
リスクがあるため、緯度経度に基づく模式図+実際のGoogle Mapsへの外部リンクと
いう構成に統一している。
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent
for sub in ["step1_astronomy", "step2_terrain", "step3_light_pollution", "step4_moonlight", "step5_cloud_forecast"]:
    sys.path.insert(0, str(ROOT / sub))

from hb_paths import DATA_ROOT, ephemeris_load as load  # noqa: E402

import site_access  # noqa: E402
from catalog import get_target  # noqa: E402
from grid_cache import FAILED_CELL_RATE_ABORT, FetchSummary, GridCloudCache, timing_line  # noqa: E402
from cloud_forecast import ECMWF_MAX_FORECAST_DAYS, ECMWF_MODEL, MSM_MAX_FORECAST_DAYS, MSM_MODEL, OpenMeteoDailyLimitError  # noqa: E402
from elevation_cloud import get_level_cloud_forecast, hourly_sky_obstruction_and_cloud_sea, level_hourly_vars  # noqa: E402

from explore_hoshibiyori import (  # noqa: E402
    JST, TARGET_ID, NUM_NIGHTS_TO_SCAN,
    TARGET_MODES, DEFAULT_TARGET_MODE, MILKYWAY_FEW_RESULTS, final_rank_key, outlook_rank_key,
    NightCandidate, FinalCandidate, OutlookCandidate,
    ORIGIN_LABELS, is_primary_origin,
    load_candidate_sites, all_nights_timeline, forecast_regime_for_night,
    stage2_cloud_filter, stage3_direction_filter, stage_outlook,
    compute_site_night_window, make_lp_store, lp_limit_text,
    ReferenceForecastUnavailable,
    add_astro_grid_argument, make_astro_cache, finish_astro_cache,
    add_estimate_argument, print_estimate, ECMWF_ONLY_NOTE, sky_openness_text,
)
import explore_hoshibiyori as _explore_module  # noqa: E402
import time_estimates  # noqa: E402
import winter_milkyway  # noqa: E402
import sky_highlights  # noqa: E402
import sky_show  # noqa: E402
from lp_source import (  # noqa: E402
    BM_ALR_THRESHOLD, BM_CITATION, BM_RANK_NOTE, BM_RELATIVE_NOTE, describe_alr,
)
from jma_weather_map import fetch_jma_weather_map, read_fetched_at as read_weather_map_fetched_at  # noqa: E402
from himawari_image import (  # noqa: E402
    ATTRIBUTION as HIMAWARI_ATTRIBUTION, HIGH_CLOUD_BRIGHTNESS_THRESHOLD, HimawariFetchError, HimawariImage,
    HimawariRateLimitError, bbox_to_px, draw_outline, fetch_regional_image, high_cloud_fraction,
    recent_basetimes, regional_view,
)
from areas import load_areas  # noqa: E402
import report_map  # noqa: E402  レポートの地図「星空レーダー」(--map real のときだけ使う。2026-12-09)

# scripts/report_courses.py・weekend_page.py もこれを読む。
OUTPUT_PATH = DATA_ROOT / "report.html"
# 星空・星座モード(--target stars)の出力先。天の川モードのreport.htmlを上書きしない
OUTPUT_PATH_STARS = DATA_ROOT / "report_stars.html"
TOP_N_TIER2 = 10

# --- JMA地上天気図(2段目「直近・行動用」、2026-09-06追加) ---
# 実況+24h予想+48h予想の3枚を画像として毎回取得・表示する(jma_weather_map.py参照)。
# 解説文は「Claudeが画像を見て書いた文章」で自動更新されないため、リポジトリ直下の
# weather_map_commentary.json(git管理外)から読み、based_onからWEATHER_MAP_COMMENTARY_MAX_AGE_HOURS
# 以内のときだけ表示する。それ以外は古い本文を出さず、画像と理由の一行だけを表示する。
WEATHER_MAP_COMMENTARY_PATH = DATA_ROOT / "weather_map_commentary.json"
WEATHER_MAP_COMMENTARY_SCHEMA = "hoshibiyori-weathermap-commentary/2"
# /1(imagesなし)は、解説が元にした画像を特定できないため解説を表示しない(画像だけを出す)。
WEATHER_MAP_COMMENTARY_LEGACY_SCHEMAS = ("hoshibiyori-weathermap-commentary/1",)
WEATHER_MAP_STEPS = ("now", "plus24h", "plus48h")
WEATHER_MAP_COMMENTARY_MAX_AGE_HOURS = 12

# 模式図(SVG)の緯度経度範囲。関東甲信越・中部+伊豆諸島+佐渡が収まる固定枠
# (実行のたびにスケールが変わらないよう、対象データに合わせて可変にはしない)。
MAP_LAT_MIN, MAP_LAT_MAX = 32.9, 38.7
MAP_LON_MIN, MAP_LON_MAX = 135.5, 141.0
MAP_REF_POINTS = [
    ("東京", 35.681, 139.767),
    ("名古屋", 35.170, 136.906),
    ("新潟", 37.902, 139.023),
]

# --- この時期の見どころガイド(2026-09-06追加、1段目「概況」に表示) ---
# 2026-11-24から、対象の選び方と値は sky_highlights.py(惑星・季節の星座・星団・流星群を、宵・夜半・明け方の
# 時間帯ごとに)が決め、ここでは文にするだけ。下の select_seasonal_targets は、月ごとの季節の判定として残してある
# (今の見どころの表示では使っていない)。
# 特定の候補地点の地形地平線には依存せず、平坦な地平線を仮定した汎用的な目安
# (MIN_GUIDE_ALT_DEG以上で「見える」とみなす)であることに注意。
CORE_TARGET_ID = "galactic_center"
SEASONAL_TARGET_IDS = ["summer_triangle", "winter_triangle", "orion", "cassiopeia"]
MAX_SEASONAL_TARGETS = 2
MIN_GUIDE_ALT_DEG = sky_highlights.GUIDE_MIN_ALT_DEG   # 15.0(2026-11-27 に sky_highlights へ移した。値は同じ)

_SEASON_STATUS_PRIORITY = {"in_season": 0, "coming_soon": 1, "leaving_soon": 2}

_COMPASS_16 = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東",
               "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"]


def compass_direction(az_deg: float) -> str:
    idx = round(az_deg / 22.5) % 16
    return _COMPASS_16[idx]


def _season_status(best_months: list[int], month: int) -> str | None:
    """指定の月が対象の見頃期間に対してどの状態か返す(in_season/coming_soon/leaving_soon/None)。

    best_monthsは季節をまたぐ場合も暦順(例: カシオペヤ座なら[10,11,12,1])で並んでいる前提。
    """
    if month in best_months:
        return "in_season"
    prev_month = 12 if month == 1 else month - 1
    next_month = 1 if month == 12 else month + 1
    if next_month == best_months[0]:
        return "coming_soon"
    if prev_month == best_months[-1]:
        return "leaving_soon"
    return None


def select_seasonal_targets(month: int, include_core: bool = True) -> list[tuple]:
    """月に応じて、常時表示の主対象+季節が近い天体を(Target, status)のペアで返す。
    include_core=False(星空・星座モード)では銀河中心を含めない。"""
    selected = []
    if include_core:
        core = get_target(CORE_TARGET_ID)
        selected.append((core, _season_status(core.best_months, month)))

    candidates = []
    for target_id in SEASONAL_TARGET_IDS:
        target = get_target(target_id)
        status = _season_status(target.best_months, month)
        if status is not None:
            candidates.append((target, status))
    candidates.sort(key=lambda c: _SEASON_STATUS_PRIORITY[c[1]])
    selected.extend(candidates[:MAX_SEASONAL_TARGETS])
    return selected

# --- 「気軽コース」判定(2026-09-06追加) ---
# ユーザーの大半が首都圏在住であるという想定に基づく、近場優先の簡易フィルタ。
# 道路距離・実際の所要時間はルート探索APIを使わないと分からないため、
# 東京駅からの直線距離で近似する(日本の道路は山がち・海岸沿いで迂回が多く、
# 実際の道路距離は直線距離の1.3〜1.5倍程度になることが多い。250kmという
# 設定値は「車で片道4〜5時間」の大まかな目安であり、正確な走行時間の
# 保証ではない。実際に近すぎる/遠すぎると感じた場合はCASUAL_RADIUS_KMを
# 調整すること)。
TOKYO_LAT, TOKYO_LON = 35.681, 139.767
CASUAL_RADIUS_KM = 250.0

# フェリー・飛行機でしか行けない離島は、直線距離が近くても「気軽」から除外する。
CASUAL_EXCLUDED_MUNICIPALITIES = ["神津島村", "三宅村", "八丈町", "佐渡市"]
# 本土の市町村に属する離島は、地点の名前で持つ(佐久島は愛知県西尾市。市ごと除くと本土の地点まで離島になる)。利用者の決定 2026-12-17
CASUAL_EXCLUDED_ISLAND_NAMES = ["佐久島"]

# 車を停めてから徒歩30分を超えるような本格的な登山・縦走を要する地点。
# 現時点ではcurated由来84件のうち判明している分のみ手動で列挙している網羅版
# ではないリスト。該当地点に気づいたら追加すること。
CASUAL_EXCLUDED_HIKE_NAMES = ["甘利山", "剱沢キャンプ場"]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    import math
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def distance_from_tokyo_km(lat: float, lon: float) -> float:
    return haversine_km(TOKYO_LAT, TOKYO_LON, lat, lon)


def is_island(name: str, municipality: str) -> bool:
    """フェリー・飛行機でしか行けない離島か(気軽コースの除外と同じ表)。"""
    return name in CASUAL_EXCLUDED_ISLAND_NAMES or any(m in municipality for m in CASUAL_EXCLUDED_MUNICIPALITIES)


def is_casual_site(name: str, municipality: str, lat: float, lon: float, requires_lift_access: bool = False) -> bool:
    if distance_from_tokyo_km(lat, lon) > CASUAL_RADIUS_KM:
        return False
    if is_island(name, municipality):
        return False
    if name in CASUAL_EXCLUDED_HIKE_NAMES:
        return False
    if requires_lift_access:
        # ロープウェイ・ゴンドラ・ケーブルカー・リフト・アルペンルート等、営業時間が
        # 定まった交通機関を使わないと到達できない地点(夜間は運行なしのため気軽コースに
        # 不適)。判定根拠はstargazing_spots.jsonのrequires_lift_access_noteを参照。
        return False
    return True

_MOON_ICONS = [
    (22.5, "🌑"), (67.5, "🌒"), (112.5, "🌓"), (157.5, "🌔"),
    (202.5, "🌕"), (247.5, "🌖"), (292.5, "🌗"), (337.5, "🌘"), (360.1, "🌑"),
]


def moon_phase_deg(ts, eph, dt_local: datetime) -> float:
    """月の位相を0(新月)〜360度(次の新月直前)の符号付きで返す(黄経差ベース)。

    moon_position.compute_moon_position()のphase_angle_deg(0=満月,180=新月、
    符号なし)は満ち欠けの方向(満ちていく/欠けていく)を区別できないため、
    アイコン選択にはここで黄経の差を使う。
    """
    t = ts.from_datetime(dt_local.astimezone(timezone.utc))
    earth = eph["earth"]
    moon_lon = earth.at(t).observe(eph["moon"]).apparent().ecliptic_latlon()[1].degrees
    sun_lon = earth.at(t).observe(eph["sun"]).apparent().ecliptic_latlon()[1].degrees
    return (moon_lon - sun_lon) % 360.0


def moon_icon_for(phase_deg: float) -> str:
    for threshold, icon in _MOON_ICONS:
        if phase_deg < threshold:
            return icon
    return "🌑"


def fmt_hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def fmt_hm_rounded(dt: datetime, round_min: int = 30) -> str:
    """概況目安として、指定した分単位(既定30分)に四捨五入した時刻を返す。"""
    total_min = dt.hour * 60 + dt.minute
    rounded_total = round(total_min / round_min) * round_min
    rounded = dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=rounded_total)
    return rounded.strftime("%H:%M")


def fmt_range(start: datetime, end: datetime) -> str:
    same_day = start.date() == end.date()
    return f"{fmt_hm(start)}〜{fmt_hm(end)}" + ("" if same_day else "(翌)")


def maps_url(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps?q={lat},{lon}"


def project(lat: float, lon: float, width: float, height: float) -> tuple[float, float]:
    x = (lon - MAP_LON_MIN) / (MAP_LON_MAX - MAP_LON_MIN) * width
    y = (MAP_LAT_MAX - lat) / (MAP_LAT_MAX - MAP_LAT_MIN) * height
    return x, y


def build_casual_weather_note(ts, eph, casual_eligible_sites: list[dict], msm_nights: list[NightCandidate],
                               cache: GridCloudCache, astro=None) -> str:
    """気軽コース圏内(距離・離島・登山・リフト等を除いた候補地)の、MSM圏内の夜における
    視界遮蔽雲量の地域傾向を1〜2文で要約する。

    stage2_cloud_filter()は「条件を満たした組み合わせ」しか返さないため、条件を
    満たさなかった大多数の地点の雲量は分からない(=なぜ気軽コースの候補が少ないのか
    説明できない)。ここでは気軽コース圏内の全地点について雲量を再計算し、
    地域全体の傾向(平均視界遮蔽雲量・通過率)を示す。同じ格子セル・同じ夜であれば
    stage2_cloud_filter()実行時に既にキャッシュ済みのため、追加のAPI呼び出しは
    ほぼ発生しない。
    """
    if not msm_nights or not casual_eligible_sites:
        return ""

    CLOUD_OBSTRUCTION_THRESHOLD = 30.0
    obstructions = []
    pass_count = 0
    total_count = 0
    for night in msm_nights:
        for site in casual_eligible_sites:
            w_start, w_end, _ = compute_site_night_window(ts, eph, site, night.night_date, astro)
            if w_start is None:
                continue
            levels = get_level_cloud_forecast(site["lat"], site["lon"], w_start, w_end, cache=cache)
            rows = hourly_sky_obstruction_and_cloud_sea(levels, site["elevation_m"])
            valid = [r["sky_obstruction"] for r in rows if r["sky_obstruction"] is not None]
            if not valid:
                continue
            avg = sum(valid) / len(valid)
            obstructions.append(avg)
            total_count += 1
            if avg <= CLOUD_OBSTRUCTION_THRESHOLD:
                pass_count += 1

    if not obstructions:
        return "気軽コース圏内の雲量データが取得できませんでした。"

    avg_all = sum(obstructions) / len(obstructions)
    if avg_all < 30:
        tone = "全体的に晴れ間が期待できる見込みです。"
    elif avg_all < 60:
        tone = "地域差が大きく、場所によって明暗が分かれる見込みです。"
    else:
        tone = "厚い雲に覆われる時間が長く、星空はあまり期待できない見込みです。"

    return (f"気軽コース圏内(東京から{CASUAL_RADIUS_KM:.0f}km圏内)の平均視界遮蔽雲量は"
            f"{avg_all:.0f}%、条件(30%以下)を満たす組み合わせは{pass_count}/{total_count}件でした。{tone}"
            "首都圏近郊は総じて候補が絞られやすいので、晴れる方角が偏っている夜は"
            "この期間だけ「硬派コース」側の遠方候補もあわせてご検討ください。")


def build_sky_guide(ts, eph, ref_lat: float, ref_lon: float, night: NightCandidate, now: datetime,
                    winter_band: dict | None = None) -> dict:
    """代表夜(通常は今夜)の見どころの値。月の有無には左右されない一般的なガイドなので、夜全体
    (天文薄明終了〜天文薄明開始)を対象にする。値は sky_highlights.build が作り、文は render_sky_guide が作る。"""
    return sky_highlights.build(_explore_module, ts, eph, ref_lat, ref_lon, night.night_date,
                                night.dark_start, night.dark_end, now, MIN_GUIDE_ALT_DEG, winter_band)


def build_sky_show(ts, eph, ref_site: dict, all_nights, now: datetime, showers: list[dict]) -> dict | None:
    """「天体ショー」の値(sky_show.build)。作れなければ None(流星群は今までどおり「この時期の見どころ」に出る)。"""
    try:
        return sky_show.build(_explore_module, ts, eph, ref_site["lat"], ref_site["lon"],
                              [(n.night_date, n.dark_start, n.dark_end) for n in all_nights], now, showers)
    except Exception as e:
        print(f"[天体ショー] 作れなかったため省きます: {type(e).__name__}: {e}")
        return None


def build_period_summary(finals: list[FinalCandidate], outlooks: list[OutlookCandidate],
                         target_mode: str = DEFAULT_TARGET_MODE) -> str:
    parts = []
    if finals:
        avg_obstruction = sum(f.mean_obstruction for f in finals) / len(finals)
        best = max(finals, key=lambda f: final_rank_key(f, target_mode))
        best_note = "" if target_mode == "stars" else f"(スコア{best.score:.0f})"
        parts.append(
            f"直近の精密予報期間は平均視界遮蔽雲量{avg_obstruction:.0f}%で、"
            f"最有力は{best.night_date}の{best.site_name}{best_note}です。"
        )
    else:
        parts.append("直近の精密予報(MSM)圏内にはまだ候補夜がありません。")

    clear_vals = [o.clear_sky_pct for o in outlooks if o.clear_sky_pct is not None]
    if clear_vals:
        avg_clear = sum(clear_vals) / len(clear_vals)
        parts.append(f"中期(見込み)期間は参考晴天率が平均{avg_clear:.0f}%程度の夜が点在しています。")
    elif outlooks:
        parts.append("中期(見込み)期間は雲量の参考値が取得できていない夜が中心です。")

    return " ".join(parts)


def parse_args(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="探索レポート(report.html)を生成する。"
                                             "光害は Black Marble 由来のALR(日本で未較正の相対指数)")
    ap.add_argument("--target", choices=TARGET_MODES, default=DEFAULT_TARGET_MODE,
                    help="milkyway=天の川(既定。report.htmlに出力) / "
                         "stars=星空・星座(銀河中心の条件を使わない。天の川は対象外。report_stars.htmlに出力)")
    add_astro_grid_argument(ap)
    add_estimate_argument(ap)
    ap.add_argument("--map", choices=MAP_MODES, default="schema",
                    help="候補の一覧の横の図。schema=今までの模式図(既定) / real=海岸線つきの地図「星空レーダー」"
                         "(夜の雲つき。地図の枠のマスの雲を取るので、通信が増えることがある。docs/report-map.md)")
    site_access.add_access_argument(ap)
    ap.add_argument("--out", metavar="ファイル",
                    help="出力先(既定: report.html。星空・星座モードは report_stars.html)。--map real を試すときなどに、ふだんのファイルを上書きしないため")
    ap.add_argument("--link-images", action="store_true",
                    help="天気図・ひまわりの画像を埋め込まず、今までどおり相対パスで参照する(既定は data: URI の 1 ファイル。2026-12-20)")
    return ap.parse_args(argv)


def _report_sites() -> list[dict]:
    """レポートの対象の地点(主軸だけ。_generate と同じ絞り方)。"""
    return [s for s in load_candidate_sites() if is_primary_origin(s["origin"])]


def main(argv=None) -> int:
    """終了コード: 0=出力済み(取得失敗があれば警告バナー付き)、2=取得失敗が多すぎる/429のためreport.htmlを更新せず中止。"""
    args = parse_args(argv)
    if args.estimate:
        return print_estimate("report", args.target, _report_sites(), args.astro_grid)
    t0 = time.perf_counter()
    # 2026-11-24: 始まりの予告(標準エラーへ1行。標準出力とレポートは変わらない)
    # 2026-12-10: `--map real` のときは地図つきの目安(map_mode は位置で渡す。time_estimates.print_start_notice の説明)
    time_estimates.print_start_notice(_explore_module, "report", args.target, _report_sites, args.astro_grid, args.map)
    cache = GridCloudCache()
    astro = make_astro_cache(args.astro_grid)
    out_path = OUTPUT_PATH_STARS if args.target == "stars" else OUTPUT_PATH
    if args.out:
        out_path = Path(args.out)
    try:
        return _generate(cache, args.target, out_path, astro, map_mode=args.map,
                         include_mountaineering=args.include_mountaineering, link_images=args.link_images)
    except OpenMeteoDailyLimitError as e:
        print(f"\n[中止] {e}。{out_path.name}は更新していません。")
        print("  " + cache.summary().console_line())
        return 2
    except ReferenceForecastUnavailable as e:
        print(f"\n[中止] {e}。{out_path.name}は更新していません。")
        print("  " + cache.summary().console_line())
        for f in cache.failures[:10]:
            print(f"  失敗セル: {f.model} lat={f.lat} lon={f.lon} 理由={f.reason}")
        return 2
    finally:
        finish_astro_cache(astro)
        # 全体の秒数と通信以外の秒数(画面表示のみ。レポートのHTMLには出さない)
        print(timing_line(time.perf_counter() - t0, cache.summary()))


def _generate(cache: GridCloudCache, target_mode: str = DEFAULT_TARGET_MODE, out_path: Path = OUTPUT_PATH,
              astro=None, map_mode: str = "schema", include_mountaineering: bool = False, link_images: bool = False) -> int:
    t_start = datetime.now(JST)
    ts = load.timescale()
    eph_path = DATA_ROOT / "step1_astronomy" / "de421.bsp"
    eph = load(str(eph_path))
    target = get_target(TARGET_ID)

    # レポートは星空撮影名所として調査済みのcurated由来地点のみを対象とする
    # (OSM viewpoint由来の751件は星空適性が未検証の参考データのため、
    # 実行時間短縮とレポートの実用性向上を兼ねて2026-09-06に対象から外した)。
    all_sites = load_candidate_sites()
    sites = [s for s in all_sites if is_primary_origin(s["origin"])]
    ref_site = next(s for s in sites if s["name"] == "石廊崎")

    lp_store = make_lp_store()
    # 「夜景系」の分類は、足切りと同じ基準(ALRの仮閾値)で引き直す
    for s in sites:
        s["site_type"] = lp_store.site_type(s["lat"], s["lon"])
    print(f"[光害] Black Marble由来のALR(相対指数)。仮閾値 {lp_limit_text(lp_store)}。出力先: {out_path.name}")

    print(f"候補地点: {len(sites)}件を読み込み(curated由来のみ、viewpoint参考データ{len(all_sites)-len(sites)}件は対象外)")
    if astro is not None:
        print(astro.start_line(sites))

    all_nights = all_nights_timeline(ts, eph, ref_site["lat"], ref_site["lon"], NUM_NIGHTS_TO_SCAN, astro)
    print(f"[概況] 直近{len(all_nights)}夜を評価")

    # 各夜の月相アイコン(概況・カレンダー共通)
    night_icons: dict = {}
    for n in all_nights:
        mid = n.sunset + (n.sunrise - n.sunset) / 2
        night_icons[n.night_date] = moon_icon_for(moon_phase_deg(ts, eph, mid))

    nights_with_window = [n for n in all_nights if n.window_start is not None]
    regimes: dict = {}
    for n in nights_with_window:
        regimes[n.night_date] = forecast_regime_for_night(cache, ref_site, n)

    msm_nights = [n for n in nights_with_window if regimes[n.night_date] == "MSM"]
    ecmwf_nights = [n for n in nights_with_window if regimes[n.night_date] == "ECMWF"]
    print(f"[レジーム判定] MSM圏内{len(msm_nights)}夜 / ECMWF圏内{len(ecmwf_nights)}夜"
          f"(無月時間帯なし{len(all_nights) - len(nights_with_window)}夜)")

    finals: list[FinalCandidate] = []
    night_view_items: list[dict] = []
    if msm_nights:
        survivors = stage2_cloud_filter(ts, eph, msm_nights, sites, cache, astro)
        finals = site_access.listed(stage3_direction_filter(ts, eph, survivors, lp_store, target_mode), include_mountaineering)
        # 「星空観賞向き」枠(2026-09-07追加): stage3の光害の足切りで気軽/硬派コースから
        # 除外される夜景系地点(site_type=="night_view")も、天気(晴れ間)条件さえ満たせば
        # 観賞向きスポットとして別枠で残す。地点ごとに最も晴れる(視界遮蔽雲量が低い)夜を1件だけ選ぶ。
        night_view_by_site: dict[str, dict] = {}
        for s in survivors:
            if s["site"].get("site_type") != "night_view" or not site_access.is_listed(site_access.access_on(s["site"], s["night"].night_date), include_mountaineering):
                continue
            name = s["site"]["name"]
            if name not in night_view_by_site or s["mean_obstruction"] < night_view_by_site[name]["mean_obstruction"]:
                night_view_by_site[name] = {
                    "site_name": name, "municipality": s["site"]["municipality"],
                    "lat": s["site"]["lat"], "lon": s["site"]["lon"],
                    "night_date": s["night"].night_date,
                    "window_start": s["window_start"], "window_end": s["window_end"],
                    "mean_obstruction": s["mean_obstruction"],
                    "access": s["site"].get("access"), "site_note": s["site"].get("site_note"),
                    "position_note": s["site"].get("position_note"),
                }
                reading = lp_store.get(s["site"]["lat"], s["site"]["lon"])
                night_view_by_site[name].update(alr=reading.alr, alr_rank_pct=reading.rank_pct)
        night_view_items = sorted(night_view_by_site.values(), key=lambda c: c["mean_obstruction"])

    outlooks: list[OutlookCandidate] = []
    if ecmwf_nights:
        outlooks = site_access.listed(stage_outlook(ts, eph, ecmwf_nights, sites, lp_store, cache, target_mode, astro),
                                      include_mountaineering)

    # MSM圏内に入るまでの残り日数
    msm_index = next((i for i, n in enumerate(all_nights) if regimes.get(n.night_date) == "MSM"), None)

    finals_casual = [f for f in finals
                     if is_casual_site(f.site_name, f.municipality, f.site_lat, f.site_lon, f.requires_lift_access)]
    tier2_casual = sorted(finals_casual, key=lambda f: final_rank_key(f, target_mode), reverse=True)[:TOP_N_TIER2]

    casual_eligible_sites = [s for s in sites
                              if is_casual_site(s["name"], s["municipality"], s["lat"], s["lon"], s["requires_lift_access"])]
    casual_weather_note = build_casual_weather_note(ts, eph, casual_eligible_sites, msm_nights, cache, astro)

    winter_bands: dict = {}
    if target_mode == "stars":
        winter_bands = {n.night_date: winter_milkyway.night_band(ts, eph, ref_site["lat"], ref_site["lon"], n.dark_start, n.dark_end)
                        for n in all_nights}

    tonight = all_nights[0]
    tonight_band = (winter_bands[tonight.night_date] if tonight.night_date in winter_bands else
                    winter_milkyway.night_band(ts, eph, ref_site["lat"], ref_site["lon"], tonight.dark_start, tonight.dark_end))
    sky_guide = build_sky_guide(ts, eph, ref_site["lat"], ref_site["lon"], tonight, t_start, tonight_band)
    show = build_sky_show(ts, eph, ref_site, all_nights, t_start, sky_guide["showers"])
    tier2_hardcore = sorted(finals, key=lambda f: final_rank_key(f, target_mode), reverse=True)[:TOP_N_TIER2]

    outlooks_by_date: dict = {}
    for o in outlooks:
        outlooks_by_date.setdefault(o.night_date, []).append(o)
    for lst in outlooks_by_date.values():
        lst.sort(key=lambda o: outlook_rank_key(o, target_mode), reverse=True)

    # 3段目の対象夜: MSM圏外(ECMWF、または無月時間帯なし)の夜すべて、日付順
    tier3_nights = [n for n in all_nights if regimes.get(n.night_date) != "MSM"]

    summary_text = build_period_summary(finals, outlooks, target_mode)

    try:
        weather_map_paths, weather_map_fetched_at = collect_weather_map(t_start)
        weather_map_html = render_weather_map_section(
            weather_map_paths, t_start, fetched_at=weather_map_fetched_at)
    except Exception as e:
        print(f"[天気図] 取得に失敗したためスキップします: {e}")
        weather_map_html = ""

    summary = cache.summary()
    print(f"\n予報取得の集計: {summary.console_line()}")
    if summary.status == "abort":
        print(f"[中止] 失敗セル率が閾値({FAILED_CELL_RATE_ABORT:.0%})以上のため、{out_path.name}は更新しません"
              "(予報が欠けた状態のレポートは候補の漏れに気づけず誤解を招くため)。")
        for f in cache.failures[:10]:
            print(f"  失敗セル: {f.model} lat={f.lat} lon={f.lon} 理由={f.reason}")
        return 2
    fetch_warning_html = render_fetch_warning(summary) if summary.status == "partial" else ""
    # 気象衛星ひまわりの実況画像は参考表示のみ(スコア・足切りには使わない)。失敗しても画像セクションを省くだけ。
    weather_map_html += build_himawari_html()
    # 2026-12-09: --map real のときだけ、一覧の横の図を地図「星空レーダー」に替える(夜の雲を取る。失敗しても結果・終了コードは変えない)
    # 2026-12-12: 予報のある全部の夜(暗い時間帯のある夜)を、夜ごとの上位で描く(登山レーダーにそろえる。利用者の決定 2026-12-11 夜)
    # 2026-12-12 朝(利用者の決定): 先の夜の地点は、地図と同じ雲(その夜の ECMWF)が少ない所から選ぶ(far_night_cloud → night_tops)
    real_maps = None
    tier3_cloud = None
    tier3_cloud_values = None
    if map_mode == "real":
        far_cloud, _ = far_night_cloud(cache, outlooks, nights_with_window, regimes)
        tops = night_tops(finals, outlooks, nights_with_window, regimes, target_mode, far_cloud=far_cloud)
        real_maps = build_real_maps(cache, tier2_casual, tier2_hardcore, finals, nights_with_window, target_mode == "stars",
                                    sea=sea_index_by_site(finals, sites, cache), tops=tops)
        # 2026-12-12 昼(利用者の決定 2): 3 段目のカレンダーも、雲で選んだ先の夜は地図と同じ地点(雲が少ない所)を先頭に出す
        tier3_cloud = calendar_cloud_picks(tops)
        # 2026-12-12 朝(利用者の決定): その夜の地点には、参考晴天率の代わりに地図の雲の値を出す
        tier3_cloud_values = calendar_cloud_values(tops)

    html_out = render_html(
        target=target, generated_at=t_start, all_nights=all_nights, night_icons=night_icons,
        regimes=regimes, msm_index=msm_index, msm_nights_count=len(msm_nights),
        tier2_casual=tier2_casual, tier2_hardcore=tier2_hardcore, casual_weather_note=casual_weather_note,
        sky_guide=sky_guide,
        tier3_nights=tier3_nights, outlooks_by_date=outlooks_by_date, summary_text=summary_text,
        weather_map_html=weather_map_html, night_view_items=night_view_items,
        fetch_warning_html=fetch_warning_html,
        target_mode=target_mode, winter_bands=winter_bands,
        few_results_note=(target_mode == "milkyway" and len(finals) + len(outlooks) < MILKYWAY_FEW_RESULTS),
        real_maps=real_maps, tier3_cloud=tier3_cloud, tier3_cloud_values=tier3_cloud_values, show=show,
    )
    if not link_images:                        # 既定は画像を data: URI にした 1 ファイル(2026-12-20。--link-images で今までの相対パス)
        html_out = embed_images(html_out)
        html_out, dropped = fit_weight(html_out)
        if dropped:
            print(f"[重さ] {IMG_DROP_NOTE.format(caps='・'.join(dropped))}", file=sys.stderr)
    size, n_uri = page_weight(html_out)
    if size > MAX_BYTES or n_uri > MAX_DATA_URIS:
        print(f"[重さ] ページが上限を超えています({size:,} バイト・data: URI {n_uri} 個。上限 {MAX_BYTES:,}・{MAX_DATA_URIS})",
              file=sys.stderr)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")

    t_end = datetime.now(JST)
    print(f"\n完了。{out_path} に出力しました(所要時間 {(t_end - t_start).total_seconds()/60:.1f}分)。")
    print(f"格子セルキャッシュ: API呼び出し(実際にOpen-Meteoへ通信){cache.call_count}回 / "
          f"キャッシュヒット{cache.cache_hit_count}回(うちディスクキャッシュ{cache.disk_hit_count}回)")
    return 0


HIMAWARI_TREND_FLAT_PT = 5  # 最古と最新の差がこのポイント以内なら「ほぼ横ばい」(機械判定。予想ではない)


@dataclass
class HimawariFrame:
    image: HimawariImage
    label: str                 # 「2時間前」「現在」など(最新のbasetimeからの差)
    fraction: float | None     # 雲域の割合(0〜1)。算出できなければNone
    shown_path: Path           # 表示する画像(エリアの外枠を重ね書きしたもの)


def himawari_frame_label(basetime_jst: datetime, latest_jst: datetime) -> str:
    minutes = round((latest_jst - basetime_jst).total_seconds() / 60)
    if minutes <= 0:
        return "現在"
    return f"{minutes // 60}時間前" if minutes % 60 == 0 else f"{minutes}分前"


def format_cloud_pct(fraction: float) -> str:
    """10%未満は小数第1位まで(0.4%)、10%以上は整数(12%)。"""
    pct = fraction * 100
    return f"{pct:.1f}%" if round(pct, 1) < 10 else f"{pct:.0f}%"


def high_cloud_fact_sentence(points: list[tuple[str, float]]) -> str:
    """[(ラベル, 割合0〜1)]を古い順に受け取り、観測値の並びと増減だけを述べる一行にする(割合は常に小数第1位)。
    増減は最古→最新(全体)と、3コマ以上のときは直近1コマ(通常は1時間)。±HIMAWARI_TREND_FLAT_PTポイント以内は
    「ほぼ横ばい」。全体が横ばいでも直近が±5ポイントを超えるときは、全体の判定語ではなく
    「直近1時間で増加/減少」とする。先の予想・理由は書かない。割合が無い(空)ときは空文字。"""
    if not points:
        return ""
    chain = " → ".join(f"{label} {frac * 100:.1f}%" for label, frac in points)
    if len(points) < 2:
        return f"雲域の割合: {chain}"
    pts = [(label, round(frac * 100, 1)) for label, frac in points]

    def delta(a: float, b: float) -> float:
        return round(b - a, 1) + 0.0  # -0.0を避ける

    def word(d: float) -> str:
        return "ほぼ横ばい" if abs(d) <= HIMAWARI_TREND_FLAT_PT else ("増加" if d > 0 else "減少")

    total = delta(pts[0][1], pts[-1][1])
    head = f"{pts[0][0]}から{total:+.1f}ポイント"
    if len(pts) < 3:
        return f"雲域の割合: {chain}({head}({word(total)}))"
    recent = delta(pts[-2][1], pts[-1][1])
    recent_label = "直近1時間" if pts[-2][0] == "1時間前" else f"{pts[-2][0]}から"
    if abs(total) <= HIMAWARI_TREND_FLAT_PT < abs(recent):
        return f"雲域の割合: {chain}({head}、{recent_label}で{word(recent)}({recent:+.1f}ポイント))"
    return f"雲域の割合: {chain}({head}({word(total)})、{recent_label}は{recent:+.1f}ポイント)"


def build_himawari_html() -> str:
    """areas.jsonの全範囲を覆う広域の赤外画像を直近2時間の最大3コマ取得してセクションHTMLにする。
    取得できたコマだけを使い、1コマも無い・失敗・429のときは空文字(省略)。"""
    try:
        areas = load_areas()
        bboxes = [(a.lat_min, a.lat_max, a.lon_min, a.lon_max) for a in areas]
        center_lat, center_lon, span = regional_view(bboxes)
        basetimes = recent_basetimes()
    except Exception as e:
        print(f"[ひまわり] 取得に失敗したため画像セクションを省略します: {e}")
        return ""
    outer = (min(b[0] for b in bboxes), max(b[1] for b in bboxes), min(b[2] for b in bboxes), max(b[3] for b in bboxes))

    images: list[HimawariImage] = []
    for bt in basetimes:
        try:
            image = fetch_regional_image(center_lat, center_lon, imgtype="ir", span=span, basetime=bt)
        except HimawariRateLimitError as e:
            print(f"[ひまわり] 429(利用上限)のため取得を中止し、画像セクションを省略します: {e}")
            return ""
        except Exception as e:
            print(f"[ひまわり] {bt} のコマを取得できず省きます: {e}")
            continue
        if image is None:
            print(f"[ひまわり] {bt} はタイルを1枚も取得できなかったためコマを省きます")
            continue
        images.append(image)
    if not images:
        print("[ひまわり] 取得できたコマが無いため画像セクションを省略します")
        return ""

    latest_jst = images[-1].basetime_jst
    frames: list[HimawariFrame] = []
    for image in images:
        px = bbox_to_px(*outer, image.x0, image.y0, image.span)
        fraction = None
        shown = image.path
        if px is not None:
            try:
                fraction = high_cloud_fraction(image.path, px)
                shown = draw_outline(image.path, px, image.path.with_name(f"outline_{image.path.stem}.png"))
            except Exception as e:
                print(f"[ひまわり] {image.basetime} の割合算出・枠線の加筆に失敗: {e}")
        frames.append(HimawariFrame(image, himawari_frame_label(image.basetime_jst, latest_jst), fraction, shown))
    print(f"[ひまわり] {len(frames)}コマ(基準時刻 {frames[-1].image.basetime_jst:%Y-%m-%d %H:%M} JST、"
          f"最新のコマのタイル{frames[-1].image.tiles_ok}/{frames[-1].image.tiles_total}枚)")
    return render_himawari_section(frames)


def render_himawari_section(frames: "list[HimawariFrame] | HimawariImage") -> str:
    if isinstance(frames, HimawariImage):  # 従来の呼び出し(1枚)との互換: 割合なしの1コマとして扱う
        frames = [HimawariFrame(frames, "現在", None, frames.path)]
    if not frames:
        return ""
    cards = []
    for f in frames:
        rel_src = f.shown_path.relative_to(DATA_ROOT).as_posix()
        time_label = f"{f.image.basetime_jst:%Y-%m-%d %H:%M} JST"
        frac_label = f"雲域の割合 {format_cloud_pct(f.fraction)}" if f.fraction is not None else "割合: 算出できず"
        cards.append(f"""
          <figure class="wmap-card">
            <img src="{html.escape(rel_src)}" alt="気象衛星ひまわり赤外画像({html.escape(f.label)})" loading="lazy">
            <figcaption>{html.escape(f.label)}({html.escape(time_label)})<br>{html.escape(frac_label)}</figcaption>
          </figure>""")
    fact = high_cloud_fact_sentence([(f.label, f.fraction) for f in frames if f.fraction is not None])
    fact_html = f'<p class="wmap-commentary">{html.escape(fact)}</p>' if fact else ""
    return f"""
      <div class="wmap-block">
        <h3>現況の雲の様子(参考) &mdash; 気象衛星ひまわり 赤外画像(左から古い順)</h3>
        <div class="wmap-row">{"".join(cards)}</div>
        {fact_html}
        <p class="wmap-caveat">実況の画像であり、予報ではありません。これから先の天気を示すものではありません。
        赤外画像は雲の温度(雲頂の高さ)を映したもので、低い雲・霧は地面との温度差が小さく見分けにくく、
        夜間は特にそうなので、晴れ曇りの断定には使わず参考に留めてください。
        「雲域の割合」は、図の黄色い枠(候補エリア全体の外枠)の中で、赤外で明るく写る範囲(画像の明るさが{HIGH_CLOUD_BRIGHTNESS_THRESHOLD}/255以上)の
        画素の割合から出した画像の明るさからの目安で、気象庁の公式の雲量ではありません(明るさの基準は暫定値です。
        タイルに含まれる純白の塗りつぶし部分は除いています)。
        候補地点の評価・順位には使っていません。画像には海岸線・県境の重ね合わせはありません。また、画像内に
        白く塗りつぶされた矩形部分が含まれることがあります(気象庁配信のタイル自体の内容で、当方の加工によるものではありません。原因は未確認です)。
        {html.escape(HIMAWARI_ATTRIBUTION)}(枠線を加筆して作成)</p>
      </div>"""


def render_fetch_warning(summary: FetchSummary) -> str:
    return (
        '<p class="fetch-warning" style="border:1px solid var(--gold);background:var(--surface-alt);'
        'border-radius:10px;padding:10px 14px;font-size:.88rem;">'
        f'⚠ 一部の予報が取得できていないため、候補から漏れている地点・夜がある可能性があります'
        f'(取得セル{summary.total_cells}件中{summary.failed}件が失敗)。時間をおいて再生成すると解消する場合があります。</p>')


def render_winter_bands(all_nights, winter_bands: dict | None) -> str:
    """冬の天の川の帯(夜ごとに1行。星空・星座モードだけ)。"""
    if not winter_bands:
        return ""
    items = "".join(f"<li><b>{n.night_date:%m/%d}</b> "
                    f"{html.escape(winter_milkyway.band_text(n.night_date, winter_bands.get(n.night_date)))}</li>"
                    for n in all_nights)
    return f"""
      <details class="sky-guide"><summary>冬の天の川の帯(夜ごと)</summary>
        <p class="group-note">カシオペヤ〜ぎょしゃ〜オリオン〜おおいぬの帯が、高度{winter_milkyway.HIGH_ALT_DEG:.0f}&deg;以上に半分以上出ている時間帯です
        (基準地点・平らな地平線の目安。時刻は30分単位に丸めています。地形・雲は見ておらず、候補の順位には使っていません)。</p>
        <ul class="guide-list">{items}</ul>
      </details>"""


def render_tier1(all_nights, night_icons, summary_text, sky_guide: dict | None = None,
                 winter_bands: dict | None = None, show: dict | None = None) -> str:
    rows = []
    for n in all_nights:
        icon = night_icons[n.night_date]
        if n.window_start is not None:
            bar_pct = min(100, n.moon_free_hours / 12.0 * 100)
            detail = f"{n.moon_free_hours:.1f}時間"
        else:
            bar_pct = 0
            detail = "無月時間帯なし"
        rows.append(f"""
          <div class="moon-tick">
            <div class="moon-date">{n.night_date.strftime('%m/%d')}</div>
            <div class="moon-icon">{icon}</div>
            <div class="moon-bar-track"><div class="moon-bar-fill" style="width:{bar_pct:.0f}%"></div></div>
            <div class="moon-detail">{html.escape(detail)}</div>
          </div>""")
    sky_guide_html = render_sky_guide(sky_guide or {}, with_showers=not show)      # 流星群は「天体ショー」があればそちらにだけ出す

    return f"""
    <section class="tier tier1">
      <div class="tier-label">1</div>
      <h2>概況 &mdash; 直近{len(all_nights)}夜の月齢タイムライン</h2>
      <p class="summary-text">{html.escape(summary_text)}</p>
      <div class="moon-timeline">{"".join(rows)}</div>
      {render_winter_bands(all_nights, winter_bands)}
      {sky_guide_html}
      {render_sky_show(show)}
    </section>"""


# --- 地図「星空レーダー」(--map real。2026-12-09) ---
# 一覧の横の図だけを替える(カード・表・数値は変えない)。描くのは report_map.py(biyori_map の写しを使う)。説明は docs/report-map.md
MAP_MODES = ("schema", "real")


# 添える文の種類(site_access.notes)→ カードの印の class。weekend_page は report_courses.NOTE_CLASSES でこの class から読む
NOTE_CLASSES = {"position_note": "position", "access_note": "access", "winter_note": "winter", "site_note": "sitenote"}


def _site_notes(c) -> dict[str, str]:
    """候補(オブジェクトか dict)に添える文(位置の確かさ・登山が必要・冬山・地点ごとの注意。site_access.py)。"""
    get = c.get if isinstance(c, dict) else (lambda k: getattr(c, k, None))
    return site_access.notes(get("access"), get("night_date"), get("site_note"), get("position_note"))


def _access_sentence(c) -> str:
    """地図の地点の文に足す注意の文(無ければ空。2026-12-16。冬山・地点ごとの注意は 2026-12-17)。"""
    return "".join(f"{v}。" for v in _site_notes(c).values())


def _access_badge(c) -> str:
    return "".join(f'<span class="badge {NOTE_CLASSES[k]}">{html.escape(v)}</span>' for k, v in _site_notes(c).items())


def _map_site(c, n: int = 0, sea: dict | None = None) -> dict:
    """候補(FinalCandidate)→ 地図に置く 1 地点(押したときの文の数字は、カードと同じ値)。
    sea: {(夜の日付 iso, 地点の名前): 見頃の区間の雲海指数}(2026-12-09。「雲の上」の印。無ければ印なし)。"""
    info = (f"見頃 {fmt_range(c.window_start, c.window_end)}(晴れ間 {c.clear_hours:.1f} 時間)。"
            f"視界遮蔽雲量 平均{c.mean_obstruction:.0f}%。"
            f"光害 {describe_alr(getattr(c, 'alr', None), getattr(c, 'alr_rank_pct', None))}。"
            f"{report_map.ORIGIN_NAME}から直線 {distance_from_tokyo_km(c.site_lat, c.site_lon):.0f} km。")
    info += _access_sentence(c)
    out = {"n": n, "night": c.night_date, "name": c.site_name, "muni": c.municipality, "lat": c.site_lat, "lon": c.site_lon,
           "info": info, "hours": c.clear_hours}
    v = (sea or {}).get((c.night_date.isoformat(), c.site_name))
    if report_map.sea_mark(v):
        out["sea"] = v
        out["info"] += report_map.SEA_SENTENCE.format(v=v)
    return out


def sea_index_by_site(finals, sites, cache) -> dict:
    """地図に出る地点(条件を通った主な地点。一覧の地点を含む)ごとの、見頃の区間の雲海指数(観測者より下の雲)の平均。
    → {(夜の日付 iso, 地点の名前): 値}(2026-12-09。「雲の上」の印のため)。予報は探索が読んだ格子セル(保存)から読む。
    区間は見頃の時刻(各行は「その時刻から 1 時間分」)。値の欠けた時刻がある地点は入れない。"""
    elev = {(s["lat"], s["lon"]): s["elevation_m"] for s in sites}
    out = {}
    for f in finals:
        e = elev.get((f.site_lat, f.site_lon))
        if e is None or f.window_start is None or f.window_end is None:
            continue
        levels = get_level_cloud_forecast(f.site_lat, f.site_lon, f.window_start, f.window_end, cache=cache)
        rows = [r for r in hourly_sky_obstruction_and_cloud_sea(levels, e)
                if f.window_start - timedelta(hours=1) < r["dt_local"] < f.window_end]
        vals = [r["cloud_sea_index"] for r in rows]
        if vals and all(v is not None for v in vals):
            out[(f.night_date.isoformat(), f.site_name)] = sum(vals) / len(vals)
    return out


COURSE_NAMES_ON_MAP = {"casual": "気軽コース", "hardcore": "硬派コース", "both": "気軽コース・硬派コースの両方"}


def one_map_numbers(tier2_casual, tier2_hardcore) -> tuple[list[int], list[int]]:
    """1 枚の地図の通しの番号(2026-12-11。仮置き)。気軽コースが 1〜N、硬派コースはその続き。
    両方のコースに入っている (夜, 地点) は気軽コースの番号を使う(同じ地点は同じ番号)。→ (気軽の番号の並び, 硬派の番号の並び)。"""
    key = lambda c: (c.night_date, c.site_name)  # noqa: E731
    num = {key(c): i for i, c in enumerate(tier2_casual, 1)}
    casual = list(range(1, len(tier2_casual) + 1))
    hard, nxt = [], len(tier2_casual)
    for c in tier2_hardcore:
        if key(c) not in num:
            nxt += 1
            num[key(c)] = nxt
        hard.append(num[key(c)])
    return casual, hard


NUMBER_NOTE = ("番号は地図と同じです。気軽コースにも入っている地点は、気軽コースの番号で出ています。"
               "並びは上からおすすめ順です。")      # 2026-12-27(本人の指示): 硬派コースの番号が 4・2・5 のように前後するときの 1 行


def has_shared_site(tier2_casual, tier2_hardcore, real_maps: dict | None) -> bool:
    """硬派コースのカードに、気軽コースの番号で出る地点があるか(地図の番号を使うときだけ)。
    夜ごとの上位の地図("tops")なら、その夜の地図の気軽コースと比べる。"""
    if not (real_maps or {}).get("numbers"):
        return False
    tops = real_maps.get("tops")
    casual = ({(c.night_date.isoformat(), c.site_name) for c in tier2_casual} if tops is None else
              {(d, k["name"]) for d, t in tops.items() for k in t["casual"]})
    return any((c.night_date.isoformat(), c.site_name) in casual for c in tier2_hardcore)


def one_map_sites(tier2_casual, tier2_hardcore, sea: dict | None = None) -> list[dict]:
    """1 枚の地図に置く一覧の地点(番号は one_map_numbers)。押したときの文の先頭にコースの名前。
    地図の上ではコースを色・形で分けない(利用者の案 2026-12-11)。"""
    cn, hn = one_map_numbers(tier2_casual, tier2_hardcore)
    hard_keys = {(c.night_date, c.site_name) for c in tier2_hardcore}
    out = []
    for c, n in zip(tier2_casual, cn):
        s = _map_site(c, n, sea)
        s["info"] = COURSE_NAMES_ON_MAP["both" if (c.night_date, c.site_name) in hard_keys else "casual"] + "。" + s["info"]
        out.append(s)
    for c, n in zip(tier2_hardcore, hn):
        if n > len(tier2_casual):
            s = _map_site(c, n, sea)
            s["info"] = COURSE_NAMES_ON_MAP["hardcore"] + "。" + s["info"]
            out.append(s)
    return out


def night_tops(finals, outlooks, nights, regimes, target_mode: str = DEFAULT_TARGET_MODE, top: int = TOP_N_TIER2,
               far_cloud: dict | None = None) -> list[dict]:
    """聞かれた夜ごとの上位(2026-12-12。利用者の決定 2026-12-11 夜: 星空レーダーを登山レーダーにそろえる)。
    → [{"night": date, "kind": "msm" | "ecmwf", "casual": [...], "hardcore": [...]}](nights の順。暗い時間帯のある夜だけ)。
    順位の付け方・候補に残す条件は変えない。「どの夜から選ぶか」だけを変える:
    - MSM の夜: 一覧と同じ finals・同じ並べ方(final_rank_key)・同じ気軽コースの条件(is_casual_site)で、その夜の中の上位 top 件。
      並べてから夜で分けるので、全部の夜の一覧(tier2)のうちその夜の分は、この並びの先頭と同じ順になる。
    - ECMWF の夜: 3 段目のカレンダーと同じ outlooks・同じ並べ方(outlook_rank_key)で、その夜の中の上位 top 件。
      星空・星座モードの outlook_rank_key は雲を使わない(光害 → 月の順)。
    far_cloud(2026-12-12 朝。利用者の決定: 先の夜の地点は、その夜の ECMWF の雲が少ない所から選ぶ): far_night_cloud の返り値
    ({夜の日付 iso: {マスの id: 雲量 %}}。地図の塗りと同じ値)。渡すと、ECMWF の夜は、並べ方はそのままで、地点の入るマスの雲が
    「少ない」所だけを上位 top 件まで選ぶ(気軽・硬派それぞれ。report_map.pick_by_cloud。2026-12-12 昼の利用者の決定 1 で
    「足りなければ半分ほどを続ける」は取り下げ。「少ない」が無い夜は 0 件)。「半分ほど」「多い」と値の無いマスの地点は入れない。
    項目を足す: "cloud"(True)、"levels"({地点の名前: (段階, 値)})、
    "others"(選ばなかったが雲の条件を通った「少ない」の候補。地図の「ほかの主な地点」)。
    その夜のマスの値が 1 つも無い(取れなかった)夜と、far_cloud を渡さないときは、今までと同じ(雲で絞り込まない。"cloud" は False)。
    MSM の夜は far_cloud を見ない(1 つも変えない)。"""
    casual_ok = lambda c: is_casual_site(c.site_name, c.municipality, c.site_lat, c.site_lon, c.requires_lift_access)  # noqa: E731
    f_sorted = sorted(finals, key=lambda f: final_rank_key(f, target_mode), reverse=True)
    o_sorted = sorted(outlooks, key=lambda o: outlook_rank_key(o, target_mode), reverse=True)
    out = []
    for n in nights:
        if n.window_start is None:
            continue
        kind = "msm" if regimes.get(n.night_date) == "MSM" else "ecmwf"
        pool = [c for c in (f_sorted if kind == "msm" else o_sorted) if c.night_date == n.night_date]
        vals = (far_cloud or {}).get(n.night_date.isoformat()) if kind == "ecmwf" else None
        if vals:
            value = lambda c, v=vals: v.get(report_map.cell_id(c.site_lat, c.site_lon))  # noqa: E731
            level = lambda c, f=value: report_map.cloud_level(f(c))  # noqa: E731
            casual, _ = report_map.pick_by_cloud([c for c in pool if casual_ok(c)], level, top)
            hardcore, _ = report_map.pick_by_cloud(pool, level, top)
            chosen = {c.site_name for c in casual + hardcore}
            # 2026-12-12 昼(利用者の決定 1): 「少ない」の地点だけ。ほかの主な地点も「少ない」だけ
            out.append({"night": n.night_date, "kind": kind, "casual": casual, "hardcore": hardcore, "cloud": True,
                        "levels": {c.site_name: (level(c), value(c)) for c in pool if level(c) == 0},
                        "others": [c for c in pool if level(c) == 0 and c.site_name not in chosen]})
            continue
        out.append({"night": n.night_date, "kind": kind,
                    "casual": [c for c in pool if casual_ok(c)][:top], "hardcore": pool[:top]})
        if kind == "ecmwf":
            out[-1]["cloud"] = False
    return out


def calendar_cloud_picks(tops) -> dict:
    """3 段目のカレンダーに使う、雲で選んだ先の夜の地点(2026-12-12 昼。利用者の決定 2: 地図と同じ選び方にそろえる)。
    → {夜の日付: [地図の硬派コースと同じ並びの候補]}(night_tops の "cloud" が True の夜だけ。0 件の夜は [])。
    硬派コースの並びは、カレンダーの並び(その夜の outlooks を outlook_rank_key の順)から「少ない」の地点だけを残したもの。
    雲で選べなかった夜・MSM の夜は入れない(カレンダーは今のまま)。"""
    return {t["night"]: list(t["hardcore"]) for t in tops if t.get("cloud")}


def calendar_cloud_values(tops) -> dict:
    """3 段目のカレンダーで、雲で選んだ先の夜の地点に出す地図の雲の値(2026-12-12 朝。利用者の決定: 参考晴天率の代わりに
    カードと同じ「地図の雲 約○%」)。→ {夜の日付: {地点名: 値(%)}}(night_tops の "cloud" が True の夜だけ)。"""
    return {t["night"]: {name: lv[1] for name, lv in t.get("levels", {}).items() if lv[1] is not None}
            for t in tops if t.get("cloud")}


def far_night_cloud(cache, outlooks, nights, regimes, stop_errors=(OpenMeteoDailyLimitError,)):
    """先の夜(MSM の範囲の外)の、候補の地点の入るマスの雲(2026-12-12 朝)。地図と同じ関数・同じ引数(モデル・日数・変数の並び・
    その夜の暗い時間帯)で GridCloudCache から読む(report_map.cells_cloud)。
    → ({夜 iso: {マス id: 値}}(night_tops の far_cloud), night_cloud_best の返り値)。先の夜・候補が無ければ (None, None)(通信しない)。
    429 などで止まっても例外は出さない(取れた分だけ。値が 1 つも無い夜は、今までどおり雲で絞り込まない)。"""
    far = {n.night_date: n for n in nights if n.window_start is not None and regimes.get(n.night_date) != "MSM"}
    cells = {report_map.cell_id(o.site_lat, o.site_lon) for o in outlooks if o.night_date in far}
    windows = {d.isoformat(): (n.window_start, n.window_end) for d, n in far.items()}
    variables = level_hourly_vars()
    cloud = report_map.cells_cloud(
        lambda lat, lon: cache.get_hourly(lat, lon, ECMWF_MODEL, ECMWF_MAX_FORECAST_DAYS, variables),
        lambda lat, lon: cache.get_hourly(lat, lon, MSM_MODEL, MSM_MAX_FORECAST_DAYS, variables),
        cells, windows, stop_errors=stop_errors, call_count=lambda: cache.call_count)
    if cloud is None:
        return None, None
    print(report_map.cloud_summary_line(cloud, len(cells)))
    return cloud["nights"], cloud


def _map_outlook_site(o, n: int = 0, level=None) -> dict:
    """先の夜(ECMWF)の候補(OutlookCandidate)→ 地図に置く 1 地点(2026-12-12)。見頃・晴れ間・視界遮蔽雲量は無い
    (3 段目のカレンダーと同じ「晴れれば … にチャンス」と参考晴天率)。晴れ間の長さは無いので hours は None。
    level(2026-12-12 朝): night_tops の "levels" の (段階, 値)。雲で選んだ夜は、雲が少ない所であることと地図の雲の値を書く。
    2026-12-12 昼(利用者の決定 3): 雲で選んだ夜は、参考晴天率を出さない(地図の雲と数字が食い違うため)。
    None(雲で絞り込んでいない夜)は今までと同じ文(参考晴天率も出す)。"""
    if level is None:
        pct = f"参考晴天率 約{o.clear_sky_pct:.0f}%" if o.clear_sky_pct is not None else "晴天率データなし"
        chance = f"晴れれば {fmt_range(o.visible_start, o.visible_end)} にチャンス({pct}。先の予報で、雲では絞り込んでいません)。"
    else:
        chance = (f"晴れれば {fmt_range(o.visible_start, o.visible_end)} にチャンス。"
                  f"{report_map.FAR_PICK_TEXT}(地図の雲 約{level[1]:.0f}%)。")
    info = (chance + f"光害 {describe_alr(getattr(o, 'alr', None), getattr(o, 'alr_rank_pct', None))}。"
            f"{report_map.ORIGIN_NAME}から直線 {distance_from_tokyo_km(o.site_lat, o.site_lon):.0f} km。")
    info += _access_sentence(o)
    return {"n": n, "night": o.night_date, "name": o.site_name, "muni": o.municipality, "lat": o.site_lat, "lon": o.site_lon,
            "info": info, "hours": None}


_ALR_TEXT_RE = re.compile(r"ALR (\d+(?:\.\d+)?)(?:[（(]主軸の地点のうち暗い方から(\d+)%[）)])?")


def night_card(c, rank: int, kind: str, stars_mode: bool, level=None) -> dict:
    """週末ページが読む、夜ごとの上位の 1 枚(2026-12-12)。MSM の夜は report_courses.parse_card がカードの HTML から読む値と
    同じ形・同じ丸め(tests/test_radar_align.py が照合する)に、"kind" を足したもの。ECMWF の夜は見頃の代わりに見える時間帯、
    視界遮蔽雲量・晴れ間の代わりに参考晴天率(clear_sky_pct)。"""
    m = _ALR_TEXT_RE.search(describe_alr(getattr(c, "alr", None), getattr(c, "alr_rank_pct", None)))
    lp = {"alr": float(m.group(1)) if m else None, "alr_rank_pct": int(m.group(2)) if m and m.group(2) is not None else None}
    base = {"rank": rank, "name": c.site_name, "municipality": c.municipality,
            "score": None if stars_mode else int(f"{c.score:.0f}"),
            "distance_km": int(f"{distance_from_tokyo_km(c.site_lat, c.site_lon):.0f}"),
            "origin": ORIGIN_LABELS.get(c.origin, c.origin), "date": c.night_date.isoformat()}
    base.update(_site_notes(c))     # 登山が必要・冬山・地点ごとの注意(あるものだけ。2026-12-16・12-17)
    if kind == "ecmwf":
        out = {**base, "window": fmt_range(c.visible_start, c.visible_end), "best_time": None, "clear_hours": None,
               "obstruction_pct": None,
               "clear_sky_pct": None if c.clear_sky_pct is None else int(f"{c.clear_sky_pct:.0f}"),
               **lp, "maps_url": maps_url(c.site_lat, c.site_lon), "kind": "ecmwf"}
        if level is not None:   # 2026-12-12 朝: 雲で選んだ夜だけ。地図の雲の段階(少ない・半分ほど)と値(%)を足す
            out["cloud_level"] = report_map.CLOUD_LEVEL_NAMES[level[0]]
            out["cloud_pct"] = int(f"{level[1]:.0f}")
        return out
    out = {**base, "window": fmt_range(c.window_start, c.window_end),
           "best_time": None if stars_mode else fmt_hm(c.best_time)}
    if stars_mode:
        out["clear_hours"] = float(f"{c.clear_hours:.1f}")
    out.update({"obstruction_pct": int(f"{c.mean_obstruction:.0f}"), **lp, "maps_url": maps_url(c.site_lat, c.site_lon),
                "kind": "msm"})
    return out


NIGHT_TOPS_TAG = '<script type="application/json" class="hb-night-tops">{}</script>'


def build_real_maps(cache, tier2_casual, tier2_hardcore, finals, msm_nights, stars_mode: bool = False, *,
                    sea: dict | None = None, tops: list[dict] | None = None) -> dict:
    """tops(2026-12-12): night_tops の返り値。渡すと「予報のある全部の夜・夜ごとの上位・0 件の夜も地図」の形にする
    (build_real_maps_by_night)。省けば今までと同じ。"""
    if tops is not None:
        return build_real_maps_by_night(cache, tier2_casual, tier2_hardcore, finals, msm_nights, stars_mode, sea=sea, tops=tops)
    return _build_real_maps_listed(cache, tier2_casual, tier2_hardcore, finals, msm_nights, stars_mode, sea=sea)


def build_real_maps_by_night(cache, tier2_casual, tier2_hardcore, finals, nights, stars_mode: bool = False, *,
                             sea: dict | None = None, tops: list[dict]) -> dict:
    """星空レーダーを登山レーダーにそろえた形(2026-12-12。利用者の決定 2026-12-11 夜)。
    - 夜: tops の全部の夜(暗い時間帯のある、予報のある夜)。nights: その夜の NightCandidate(暗い時間帯 window_start・window_end)。
    - ピン: 夜ごとの上位(気軽コースが 1〜N、硬派コースはその続き。同じ地点は同じ番号。PR #52 の決まりを夜ごとに)。
      全部の夜の一覧(tier2)のカードの番号は、その夜のピンの番号にする(返り値の numbers)。
    - 雲: 全部の夜の暗い時間帯を night_cloud_best に渡す(MSM の値がある時刻は MSM、無い時刻は ECMWF。今までと同じ計算)。
      MSM の範囲の外の夜は ECMWF だけで塗られ、その夜を選ぶと FAR_NOTE の 1 行が出る。
    - 枠: 陸地のデータの範囲に収まるように一覧の地点を選ぶ(report_map.fit_sites)。
    - 0 件の夜: 雲だけの地図と「この夜は、条件を通った地点がありません。」。
    返り値は今までと同じ形に、"tops"(週末ページが読む夜ごとの上位。地図のかたまりの後ろに JSON で置く)を足したもの。"""
    origin = {"name": report_map.ORIGIN_NAME, "lat": TOKYO_LAT, "lon": TOKYO_LON}
    listed, others, cards, num = [], {}, {}, {}
    for t in tops:
        d, kind = t["night"], t["kind"]
        lv = t.get("levels") or {}
        site = ((lambda c, n: _map_site(c, n, sea)) if kind == "msm" else
                (lambda c, n, lv=lv: _map_outlook_site(c, n, lv.get(c.site_name))))
        cn, hn = one_map_numbers(t["casual"], t["hardcore"])
        hard_keys = {c.site_name for c in t["hardcore"]}
        for c, n in zip(t["casual"], cn):
            s = site(c, n)
            s["info"] = COURSE_NAMES_ON_MAP["both" if c.site_name in hard_keys else "casual"] + "。" + s["info"]
            listed.append(s)
            num[("casual", d, c.site_name)] = n
        for c, n in zip(t["hardcore"], hn):
            num[("hardcore", d, c.site_name)] = n
            if n > len(t["casual"]):
                s = site(c, n)
                s["info"] = COURSE_NAMES_ON_MAP["hardcore"] + "。" + s["info"]
                listed.append(s)
        cards[d.isoformat()] = {"kind": kind,
                                "casual": [night_card(c, n, kind, stars_mode, lv.get(c.site_name)) for c, n in zip(t["casual"], cn)],
                                "hardcore": [night_card(c, n, kind, stars_mode, lv.get(c.site_name)) for c, n in zip(t["hardcore"], hn)]}
        if t.get("cloud"):                       # 2026-12-12 朝: 先の夜を雲で選んだ夜だけ(ほかの夜の形は今までと同じ)
            cards[d.isoformat()]["cloud"] = True
    for f in finals:
        others.setdefault(f.night_date, []).append(_map_site(f, 0, sea))
    for t in tops:
        if t["kind"] == "ecmwf":
            # 2026-12-12 朝: 雲で選んだ先の夜は、雲の条件を通ったほかの地点も「ほかの主な地点」に出す(3 晩先までの夜とそろえる)
            lv = t.get("levels") or {}
            others.setdefault(t["night"], []).extend(_map_outlook_site(o, 0, lv.get(o.site_name)) for o in t.get("others") or [])
    shown = [t["night"] for t in tops]
    far = {t["night"] for t in tops if t["kind"] == "ecmwf"}
    first = (tier2_casual or tier2_hardcore or [None])[0]
    start_night = first.night_date if first is not None else next((s["night"] for s in listed), None)
    keep, _ = report_map.fit_sites(listed, origin)
    frames = [report_map.frame_for(keep, origin)]
    windows = {n.night_date.isoformat(): (n.window_start, n.window_end) for n in nights if n.night_date in set(shown)}
    cloud = None
    if windows:
        variables = level_hourly_vars()
        cloud = report_map.night_cloud_best(
            lambda lat, lon: cache.get_hourly(lat, lon, ECMWF_MODEL, ECMWF_MAX_FORECAST_DAYS, variables),
            lambda lat, lon: cache.get_hourly(lat, lon, MSM_MODEL, MSM_MAX_FORECAST_DAYS, variables),
            frames, windows, stop_errors=(OpenMeteoDailyLimitError,), call_count=lambda: cache.call_count)
        print(report_map.summary_line(cloud))
    part = report_map.render("all", listed, others, cloud, origin, nights=shown, far=far, fit=True, start_night=start_night)
    payload = json.dumps({"schema": "hoshibiyori-night-tops/1", "nights": cards}, ensure_ascii=False,
                         separators=(",", ":")).replace("</", "<\\/")
    maps = {"all": report_map.marked("all", part, listed, shown) + (NIGHT_TOPS_TAG.format(payload) if part else "")}
    maps["numbers"] = {"casual": [num.get(("casual", c.night_date, c.site_name), i) for i, c in enumerate(tier2_casual, 1)],
                       "hardcore": [num.get(("hardcore", c.night_date, c.site_name), i) for i, c in enumerate(tier2_hardcore, 1)]}
    maps["tops"] = cards
    if sea:
        maps["sea"] = {(s["night"].isoformat(), s["name"]) for s in listed if "sea" in s}
    return maps


def _build_real_maps_listed(cache, tier2_casual, tier2_hardcore, finals, msm_nights, stars_mode: bool = False, *,
                            sea: dict | None = None) -> dict:
    """星空レーダー(--map real)。2026-12-11(作業ブランチ feature/radar-one-map): 気軽・硬派の一覧の地点を 1 枚の地図にまとめた。
    → {"all": HTML, "numbers": {"casual": [...], "hardcore": [...]}}(番号は one_map_numbers。カードの番号もこれ)。
    以下は 2 枚だったときからの説明(雲の取り方は同じ):
    夜の雲は、地図の枠のマスの四隅の ECMWF・MSM の格子点を、探索と同じ引数(モデル・日数・変数の並び)で GridCloudCache から読む
    (探索が取った格子点は通信しない)。429 などで取れなくても、レポートの結果・終了コードは変えない(取れた分だけを塗る)。
    塗り方は 1 つ(利用者の決定 2026-12-09: MSM 優先・夜のうち、いちばん晴れる続きの 3 時間。report_map.night_cloud_best)。
    塗り方を選ぶ引数は無い(2026-12-10 の利用者の決定で、1 つの値しか受けない引数を無くした)。
    sea: sea_index_by_site の返り値(「雲の上」の印とカードの印。無ければ印なし)。返り値の "sea" は印を付けた (夜, 地点) の set。"""
    origin = {"name": report_map.ORIGIN_NAME, "lat": TOKYO_LAT, "lon": TOKYO_LON}
    listed = {"all": one_map_sites(tier2_casual, tier2_hardcore, sea)}
    others: dict = {}
    for f in finals:
        others.setdefault(f.night_date, []).append(_map_site(f, 0, sea))
    frames = [report_map.frame_for(v, origin) for v in listed.values() if v]
    used = {s["night"] for v in listed.values() for s in v}
    windows = {n.night_date.isoformat(): (n.window_start, n.window_end) for n in msm_nights if n.night_date in used}
    cloud = None
    if frames and windows:
        variables = level_hourly_vars()
        cloud = report_map.night_cloud_best(
            lambda lat, lon: cache.get_hourly(lat, lon, ECMWF_MODEL, ECMWF_MAX_FORECAST_DAYS, variables),
            lambda lat, lon: cache.get_hourly(lat, lon, MSM_MODEL, MSM_MAX_FORECAST_DAYS, variables),
            frames, windows, stop_errors=(OpenMeteoDailyLimitError,), call_count=lambda: cache.call_count)
        print(report_map.summary_line(cloud))
    # 2026-12-11: 週末ページが取り出せるように、地図のかたまりの前後に目印(HTML のコメント。見た目は変わらない)
    maps = {k: report_map.marked(k, report_map.render(k, v, others, cloud, origin), v) for k, v in listed.items()}
    cn, hn = one_map_numbers(tier2_casual, tier2_hardcore)
    maps["numbers"] = {"casual": cn, "hardcore": hn}
    if sea:
        maps["sea"] = {(s["night"].isoformat(), s["name"]) for v in listed.values() for s in v if "sea" in s}
    return maps


def _schema_panel(cards) -> str:
    """今までの模式図と説明の 1 行(--map schema。中身は変えていない)。"""
    return f"""{render_map_svg(cards)}
              <p class="map-caption">緯度経度に基づく模式図(実座標の地図ではありません)。番号ピンをクリックすると実際のGoogleマップが新しいタブで開きます。</p>"""


def render_map_svg(cards) -> str:
    width, height = 320, 380
    ref_dots = []
    for label, lat, lon in MAP_REF_POINTS:
        x, y = project(lat, lon, width, height)
        ref_dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" class="ref-dot"/>'
                         f'<text x="{x+5:.1f}" y="{y+3:.1f}" class="ref-label">{html.escape(label)}</text>')

    pins = []
    for i, c in enumerate(cards, 1):
        x, y = project(c.site_lat, c.site_lon, width, height)
        pins.append(f"""
          <a href="{maps_url(c.site_lat, c.site_lon)}" target="_blank" rel="noopener" class="pin-link">
            <circle cx="{x:.1f}" cy="{y:.1f}" r="10" class="pin"/>
            <text x="{x:.1f}" y="{y:.1f}" class="pin-num" dy=".33em">{i}</text>
          </a>""")

    return f"""
    <svg viewBox="0 0 {width} {height}" class="schema-map" role="img" aria-label="候補地点の模式図(実座標の地図ではありません)">
      <rect x="0" y="0" width="{width}" height="{height}" class="map-bg"/>
      {"".join(f'<line x1="0" y1="{height*i/4:.0f}" x2="{width}" y2="{height*i/4:.0f}" class="grid-line"/>' for i in range(1,4))}
      {"".join(f'<line x1="{width*i/4:.0f}" y1="0" x2="{width*i/4:.0f}" y2="{height}" class="grid-line"/>' for i in range(1,4))}
      {"".join(ref_dots)}
      {"".join(pins)}
    </svg>"""


def _light_pollution_stat(c) -> str:
    """候補カードの光害の欄。相対指数ALRと順位(日本向けの較正が無いため空の明るさの等級は出さない)。"""
    return (f'<div><dt>光害(相対指数)</dt><dd>{html.escape(describe_alr(getattr(c, "alr", None), getattr(c, "alr_rank_pct", None)))}'
            f'</dd></div>')


def _sky_openness_stat(c) -> str:
    """星空・星座モードの候補カードの「空の開け」(順位には使わない)。"""
    text = sky_openness_text(getattr(c, "sky_openness", None))
    return f'<div><dt>空の開け</dt><dd>{html.escape(text)}</dd></div>' if text is not None else ""


def _wide(map_panel, cls) -> str:
    """--map real のときだけ、図の枠を広げるクラスを付ける(2026-12-09 昼。仮 3。模式図のときは "" で今までと同じ)。"""
    return "" if map_panel is None else " " + cls


def _sea_badge(c, sea) -> str:
    """カードの「雲海の上の見込み」の印(地図の「雲の上」の印と同じ地点。印が無ければ "")。"""
    if not sea or (c.night_date.isoformat(), c.site_name) not in sea:
        return ""
    return ('\n                '
            f'<span class="badge sea" style="background:#E8F2FB;border:1px solid {report_map.SEA_RING};'
            f'color:#1F5F99">{html.escape(report_map.SEA_BADGE)}</span>')


def render_candidate_group(cards, group_title: str, group_note: str, empty_note: str, weather_note: str = "",
                           stars_mode: bool = False, map_panel: str | None = None, sea: set | None = None,
                           numbers: list[int] | None = None, number_note: str = "") -> str:
    """map_panel: 図の枠(map-panel)の中身。None なら今までの模式図(--map schema)。--map real のときは report_map の地図。
    "" なら図の枠を置かない(1 枚の地図をほかのコースの枠に置いたとき。2026-12-11)。
    numbers: カードの番号(1 枚の地図の通しの番号。無ければ今までどおり 1, 2, …)。
    number_note: 番号の見方の 1 行(NUMBER_NOTE。番号が前後する一覧だけ。カードのすぐ上に出す)。
    sea: 「雲海の上の見込み」の印を付ける (夜の日付 iso, 地点の名前) の set(2026-12-09。--map real のときだけ。無ければ今までと同じ)。"""
    weather_html = f'<p class="weather-note">🌤 {html.escape(weather_note)}</p>' if weather_note else ""

    if not cards:
        # 2026-12-12: 一覧が空でも、星空レーダー(--map real)があれば地図は出す(0 件の夜も地図を出す。登山レーダーにそろえる)
        map_html = (f'\n          <div class="map-panel{_wide(map_panel, report_map.WIDE_PANEL_CLASS)}">{map_panel}</div>'
                    if map_panel else "")
        return f"""
        <div class="cand-group">
          <h3 class="group-title">{html.escape(group_title)}</h3>
          <p class="group-note">{html.escape(group_note)}</p>
          {weather_html}
          <p class="empty-note">{html.escape(empty_note)}</p>{map_html}
        </div>"""

    if number_note:
        weather_html += f'<p class="number-note">{html.escape(number_note)}</p>'
    cards_html = []
    for i, c in enumerate(cards, 1):
        if numbers:
            i = numbers[i - 1]
        origin_label = ORIGIN_LABELS.get(c.origin, c.origin)
        dist_km = distance_from_tokyo_km(c.site_lat, c.site_lon)
        cards_html.append(f"""
          <div class="cand-card">
            <div class="cand-rank">{i}</div>
            <div class="cand-body">
              <h3>{html.escape(c.site_name)}<span class="cand-muni">（{html.escape(c.municipality)}）</span></h3>
              <div class="cand-badges">
                {"" if stars_mode else f'<span class="badge score">スコア {c.score:.0f}</span>'}
                <span class="badge origin">{html.escape(origin_label)}</span>
                <span class="badge dist">東京から直線{dist_km:.0f}km</span>{_sea_badge(c, sea)}{_access_badge(c)}
              </div>
              <dl class="cand-stats">
                <div><dt>見頃</dt><dd>{fmt_range(c.window_start, c.window_end)}{f"(晴れ間 {c.clear_hours:.1f}時間)" if stars_mode else f"(狙い目 {fmt_hm(c.best_time)})"}</dd></div>
                <div><dt>日付</dt><dd>{c.night_date}</dd></div>
                <div><dt>視界遮蔽雲量</dt><dd>平均{c.mean_obstruction:.0f}%</dd></div>
                {_light_pollution_stat(c)}
                {_sky_openness_stat(c) if stars_mode else ""}
              </dl>
              <a class="btn-maps" href="{maps_url(c.site_lat, c.site_lon)}" target="_blank" rel="noopener">📍 Googleマップで開く</a>
            </div>
          </div>""")

    if map_panel == "":
        return f"""
        <div class="cand-group">
          <h3 class="group-title">{html.escape(group_title)}</h3>
          <p class="group-note">{html.escape(group_note)}</p>
          {weather_html}
          <div class="cand-grid">{"".join(cards_html)}</div>
        </div>"""
    return f"""
        <div class="cand-group">
          <h3 class="group-title">{html.escape(group_title)}</h3>
          <p class="group-note">{html.escape(group_note)}</p>
          {weather_html}
          <div class="tier2-layout{_wide(map_panel, report_map.WIDE_LAYOUT_CLASS)}">
            <div class="cand-grid">{"".join(cards_html)}</div>
            <div class="map-panel{_wide(map_panel, report_map.WIDE_PANEL_CLASS)}">
              {_schema_panel(cards) if map_panel is None else map_panel}
            </div>
          </div>
        </div>"""


def _night_view_lp_stat(c: dict) -> str:
    return (f'<div><dt>光害(相対指数)</dt><dd>{html.escape(describe_alr(c["alr"], c.get("alr_rank_pct")))}'
            f'(天の川撮影の目安は仮閾値 ALR {BM_ALR_THRESHOLD}以下)</dd></div>')


def render_night_view_group(items: list[dict]) -> str:
    """光害が強く天の川撮影の基準(ALRの仮閾値)を満たさない「夜景系」地点向けの、
    「星空撮影に適する」ではなく「星空観賞が期待できる」ことだけを示す別枠セクション。

    2026-09-07追加。夜景で有名な高台(菜の花台・高尾山等)は、天の川銀河中心のような
    淡い対象の撮影には向かないため気軽/硬派コースの候補からは除外されるが、晴れていれば
    肉眼で星や明るい天体を楽しむことは十分できる。「撮影に適する」と「観賞が期待できる」を
    別バッジ(別セクション)として区別することで、除外理由を明示しつつ観賞用途の情報は残す。
    """
    if not items:
        return ""

    cards_html = []
    for c in items:
        cards_html.append(f"""
          <div class="cand-card nv-card">
            <div class="cand-rank">🌃</div>
            <div class="cand-body">
              <h3>{html.escape(c['site_name'])}<span class="cand-muni">（{html.escape(c['municipality'])}）</span></h3>
              <div class="cand-badges">
                <span class="badge nv">星空観賞向き(撮影には不向き)</span>{_access_badge(c)}
              </div>
              <dl class="cand-stats">
                <div><dt>晴れ間</dt><dd>{fmt_range(c['window_start'], c['window_end'])}</dd></div>
                <div><dt>日付</dt><dd>{c['night_date']}</dd></div>
                <div><dt>視界遮蔽雲量</dt><dd>平均{c['mean_obstruction']:.0f}%</dd></div>
                {_night_view_lp_stat(c)}
              </dl>
              <a class="btn-maps" href="{maps_url(c['lat'], c['lon'])}" target="_blank" rel="noopener">📍 Googleマップで開く</a>
            </div>
          </div>""")

    return f"""
        <div class="cand-group nv-group">
          <h3 class="group-title">🌃 星空観賞向きスポット(天の川撮影には不向き)</h3>
          <p class="group-note">夜景で有名な高台など、光害が強く天の川の淡い構造は写りにくい(光害の相対指数ALRが
          撮影向きの基準を超える)ため気軽/硬派コースの候補からは除外した地点です。ただし晴れていれば
          肉眼で星や明るい天体・夜景と星空を組み合わせた撮影を楽しむには十分な条件です。</p>
          <div class="cand-grid">{"".join(cards_html)}</div>
        </div>"""


def _guide_hm(dt: datetime, base) -> str:
    """見どころの時刻(30分単位に丸め、翌日なら「翌」を付ける)。"""
    rounded = sky_highlights.display_time(dt)
    return f"{'翌' if rounded.date() > base else ''}{rounded:%H:%M}"


def _guide_direction(az: float, alt: float) -> str:
    # 高度80°超(天頂付近)は方位角の変化が急峻で特定の方角として示す意味が薄いため「ほぼ天頂」と表現する
    return "ほぼ天頂" if alt >= 80 else f"{compass_direction(az)}の高度{alt:.0f}°"


def _guide_moon(intervals: list[dict], base) -> str:
    shown = winter_milkyway.shown_moon_intervals(intervals, base, _guide_hm)
    return "月は" + "・".join(shown) + "に出ている" if shown else "月は出ていない"


def _guide_window(m: dict, base) -> str:
    return (f"{_guide_hm(m['start'], base)}〜{_guide_hm(m['end'], base)}、"
            f"{_guide_hm(m['peak_time'], base)}ごろ{_guide_direction(m['peak_az'], m['peak_alt'])}")


def _guide_member(m: dict) -> str:
    return m["name"] + ("〈月明かりで見えにくい〉" if m["faint_in_moonlight"] else "")


def guide_item_text(item: dict, base) -> tuple[str, str]:
    """(見出し, 説明)。"""
    if item["type"] == "planets":
        return item["name"], "・".join(f"{m['name']}({_guide_window(m, base)})" for m in item["members"])
    members = item["members"]
    rep = next((m for m in members if m["name"] == item["name"]), None)
    if rep is None:
        rep = max(members, key=lambda m: m["peak_alt"])
        if len(members) == 1 and item["name"] != rep["name"]:
            return f"{_guide_member(rep)}({item['name']})", _guide_window(rep, base)
        others = members
    else:
        others = [m for m in members if m is not rep]
    names = "・".join(_guide_member(m) for m in others)
    head = _guide_member(rep) if rep["name"] == item["name"] else item["name"]
    return head + (f"({names})" if names else ""), _guide_window(rep, base)


def guide_shower_text(s: dict) -> tuple[str, str]:
    """流星群の(見出し, 説明)。"""
    peak_base = s["peak_time"].date()
    parts = [f"極大は{peak_base.month}月{peak_base.day}日 {_guide_hm(s['peak_time'], peak_base)}ごろ(日本時間)"]
    if s["night_date"] is not None:
        d = s["night_date"]
        if s["radiant_start"] is not None:
            # 短すぎる時間帯は、月・惑星・星と同じ決まり(is_displayable)で見分け、時刻を書かない(行は外さない)
            start, end = _guide_hm(s["radiant_start"], d), _guide_hm(s["radiant_end"], d)
            when = (f"{start}〜{end}" if winter_milkyway.is_displayable(s["radiant_start"], s["radiant_end"], start, end)
                    else f"{winter_milkyway.DISPLAY_STEP_MIN}分より短い")
            parts.append(f"極大の夜({d.month}月{d.day}日の夜)に放射点が高度{sky_highlights.RADIANT_MIN_ALT_DEG:.0f}°以上に出ているのは{when}")
        else:
            parts.append(f"極大の夜({d.month}月{d.day}日の夜)には放射点が高度{sky_highlights.RADIANT_MIN_ALT_DEG:.0f}°以上に出ない")
        parts.append(f"{_guide_moon(s['moon_up_intervals'], d)}(輝面比{s['moon_illuminated_fraction']:.0%})")
    if s.get("japan_hourly_text"):       # 日本の暗い空で見える数。理想の条件での数(ZHR)は本文に出さない(2026-12-24)
        parts += [f"見える数の目安は、暗い空で1時間に{s['japan_hourly_text']}個ほど", sky_highlights.METEOR_CITY_NOTE]
    parts.append(sky_highlights.METEOR_SURGE_NOTE)
    return s["name"], "。".join(parts)


def render_sky_guide(sky_guide: dict, with_showers: bool = True) -> str:
    """with_showers が偽なら流星群を出さない(「天体ショー」の枠に出すとき。2 か所に重ねない。2026-12-24)。"""
    if not sky_guide:
        return ""
    base = sky_guide["night_date"]
    min_alt = sky_guide["min_alt_deg"]

    def li(head: str, text: str) -> str:
        return f"<li><b>{html.escape(head)}</b>: {html.escape(text)}</li>"
    blocks = []
    for slot in sky_guide["slots"]:
        # 月明かりのある時間帯でも、表示の刻みより短い区間しか無ければ月のことは書かない(「月は出ていない」とは書かない)
        moon = (f"、{_guide_moon(slot['moon_up_intervals'], base)}" if slot["moonlit"]
                and winter_milkyway.shown_moon_intervals(slot["moon_up_intervals"], base, _guide_hm) else "")
        rows = ("".join(li(*guide_item_text(i, base)) for i in slot["items"])
                or f"<li>高度{min_alt:.0f}&deg;以上に{winter_milkyway.DISPLAY_STEP_MIN}分以上出る対象はありません</li>")
        blocks.append(f'<h4 class="guide-slot">{html.escape(slot["label"])}'
                      f'({html.escape(_guide_hm(slot["start"], base))}〜{html.escape(_guide_hm(slot["end"], base))}{html.escape(moon)})</h4>'
                      f'<ul class="guide-list">{rows}</ul>')
    extra = []
    if sky_guide.get("winter_band") is not None and sky_guide["winter_band"]["high_start"] is not None:
        head, text = winter_milkyway.band_text(base, sky_guide["winter_band"]).split(": ", 1)
        extra.append(li(head, text))
    if with_showers:
        extra += [li(*guide_shower_text(s)) for s in sky_guide["showers"]]
    if extra:
        blocks.append(f'<h4 class="guide-slot">天の川の帯{"・流星群" if with_showers else ""}</h4><ul class="guide-list">{"".join(extra)}</ul>')
    hidden = ""
    if sky_guide["not_visible"]:
        names = "、".join(n["name"] + (f"(次に見えるのは{n['next_month']}月ごろ)" if n["next_month"] else "")
                         for n in sky_guide["not_visible"])
        hidden = f'<p class="group-note">今の時期は見えません: {html.escape(names)}</p>'
    if not blocks and not hidden:
        return ""
    return f"""
        <div class="sky-guide">
          <h3 class="group-title">🌌 この時期の見どころ</h3>
          <p class="group-note">対象地点固有の地形は考慮しない一般的な目安です(地平線から{min_alt:.0f}&deg;以上を「見える」の基準、
          時刻は30分単位に丸めています)。直近数日はほぼ同じ見え方のため今夜の分を代表として表示しています。
          実際に見えるかどうかは地形・雲量に左右されます。時間帯ごとに最大{sky_highlights.MAX_ITEMS_PER_SLOT}件(惑星 → その時間帯に南中する対象 → そのほか)です。
          見える時間が{winter_milkyway.DISPLAY_STEP_MIN}分より短い対象は、その時間帯には出しません。
          元の値のうち、照らしていないのは星・星団の座標だけで、星表と照らしていない目安です
          (流星群の値は、流星群の一覧[Wikipedia「List of meteor showers」]と2026年11月24日に照合済みです)。</p>
          {"".join(blocks)}
          {hidden}
        </div>"""


# --- 「天体ショー」の枠(2026-12-24)。値は sky_show.build。1件1行で、行の先頭はふつうの言葉、数字は後ろ ---

def _show_moment(dt: datetime) -> str:
    return f"{dt.month}月{dt.day}日 {dt:%H:%M}"


def _show_conjunction(c: dict) -> tuple[str, str]:
    d = c["night_date"]
    return (f"{sky_show.md(d)}の夜、月と{c['name']}が近づきます",
            f"いちばん近いのは{_guide_hm(c['closest_time'], d)}ごろ、{_guide_direction(c['az_deg'], c['alt_deg'])}(月との間は{c['separation_deg']:.1f}°)")


def _show_full_moon(m: dict, this_year: int) -> tuple[str, str]:
    d, names = m["shown_night"], sky_show.mn.labels(m, this_year)
    parts = []
    if d != m["view_night"]:
        parts.append(f"満月の瞬間は{_show_moment(m['time'])}(昼)")
    elif m["in_daytime"]:
        parts.append(f"満月の瞬間({_show_moment(m['time'])})は昼なので、近いほうの夜({sky_show.md(d)}の夜)が見どころ")
    if m["rise"] is not None:
        parts.append(f"月の出は{_guide_hm(m['rise']['time'], d)}ごろ、{compass_direction(m['rise']['az_deg'])}の空")
    if not m["in_daytime"]:
        parts.append(f"満月の瞬間は{_show_moment(m['time'])}")
    parts.append(f"距離は約{m['distance_km'] / 10000:.1f}万km")
    note = sky_show.mn.color_note(m["names"])
    return (f"{sky_show.md(d)}の夜、満月(" + "・".join(names) + ")", "。".join(parts + ([note] if note else [])))


def _show_phase(p: dict) -> tuple[str, str]:
    d, at = p["night_date"], f"瞬間は{_show_moment(p['time'])}"
    if p["name"] == "新月":
        return f"{sky_show.md(d)}の夜、新月", f"月明かりが無く、星を見やすいころ。{at}"
    key, word = ("set", "月の入り") if p["name"] == "上弦" else ("rise", "月の出")
    e = p[key]
    when = f"{word}は{_guide_hm(e['time'], d)}ごろ。" if e is not None else ""
    return f"{sky_show.md(d)}の夜、{p['name']}の半月", f"{when}{at}"


def _show_fuji(p: dict) -> tuple[str, str]:
    r, s = p["best_ahead"], p["spot"]
    span = sky_show.md(p["first"]) if p["first"] == p["last"] else f"{sky_show.md(p['first'])}〜{sky_show.md(p['last'])}"
    what = ("朝日" if r["motion"] == "昇る" else "夕日") if p["body"] == "sun" else "月"
    unconfirmed = f"({sky_show.fa.UNCONFIRMED})" if s.get("coordinate_status") == "unconfirmed" else ""
    text = (f"富士山の頂上に{what}が重なる見込み。これからでいちばん重なるのは{_show_moment(r['time'])}ごろ、"
            f"{_guide_direction(r['az_deg'], r['alt_deg'])}")
    if r["illuminated_fraction"] is not None:
        text += f"(月の輝面比{r['illuminated_fraction']:.0%}。{sky_show.fa.PEARL_NOTE})"
    return f"{span}、{s['name']}{unconfirmed}で{p['name']}", text + (f"。{s['note']}" if s.get("note") and p["body"] == "sun" and s["direction"] == "夕" and "明かり" in s["note"] else "")


def sky_show_blocks(show: dict | None) -> list[tuple[str, list[tuple[str, str]], str]]:
    """「天体ショー」の(種類の見出し, [(行の先頭, 数字など)], 注記)。何も無い種類は入れない。scripts/sky_events.py も使う。"""
    if not show:
        return []
    showers = []
    for s in show["showers"]:
        head, text = guide_shower_text(s)
        showers.append((f"{sky_show.md(s['night_date'])}の夜、{head}" if s["night_date"] is not None else head, text))
    moon = [(m["shown_night"], _show_full_moon(m, show["year"])) for m in show["full_moons"]]
    moon += [(p["night_date"], _show_phase(p)) for p in show["phases"]]
    moon += [(x["date"], (f"{sky_show.md(x['date'])}の夜、{x['name']}", "")) for x in show["traditional"]]
    moon = [row for _d, row in sorted(moon, key=lambda x: x[0])]
    if show["moon_nights"]:
        nights = "・".join(sky_show.md(d) for d in show["moon_nights"])
        moon.append((f"{nights}は、月の観察に向く夜です", "満月の前後で月が明るく、星空の条件は厳しい夜です"))
    moon_note = f"{sky_show.mn.NAMES_NOTE}。{sky_show.mn.SUPERMOON_NOTE}。" if show["full_moons"] else ""
    near_note = "星・星団の座標は、星表と照らしていない目安です。" if any(c["coordinates_unverified"] for c in show["conjunctions"]) else ""
    fuji = [_show_fuji(p) for p in show["fuji"]]
    if not fuji and show["fuji_next"] is not None:
        head, text = _show_fuji(show["fuji_next"])
        fuji = [(f"次は{head}", text)]
    blocks = [("流星群", showers, ""), ("月と惑星・明るい星の接近", [_show_conjunction(c) for c in show["conjunctions"]], near_note),
              ("月の満ち欠け", moon, moon_note), ("ダイヤモンド富士・パール富士", fuji, "".join(sky_show.fa.NOTES))]
    return [b for b in blocks if b[1]]


def render_sky_show(show: dict | None) -> str:
    """「天体ショー」の枠。全部無ければ空。"""
    blocks = ""
    for title, rows, note in sky_show_blocks(show):
        items = "".join(f"<li><b>{html.escape(a)}</b>{': ' + html.escape(b) if b else ''}</li>" for a, b in rows)
        blocks += (f'<h4 class="guide-slot">{html.escape(title)}</h4><ul class="guide-list">{items}</ul>'
                   + (f'<p class="group-note">{html.escape(note)}</p>' if note else ""))
    if not blocks:
        return ""
    return f"""
        <div class="sky-guide sky-show">
          <h3 class="group-title">🌠 天体ショー</h3>
          <p class="group-note">{html.escape(sky_show.md(show["first"]))}の夜から{html.escape(sky_show.md(show["last"]))}の夜までの話題です(流星群は{sky_highlights.METEOR_DAYS_AHEAD}日先まで)。
          基準の地点・平らな地平線の計算で、地形・雲は見ていません。候補の順位には使っていません。</p>
          {blocks}
        </div>"""


_WEATHER_MAP_STEP_LABELS = {"now": "実況", "plus24h": "24時間後の予想", "plus48h": "48時間後の予想"}


def _commentary_image_paths(images, root: Path) -> list[Path] | None:
    """解説JSONの images({"now":…, "plus24h":…, "plus48h":…})を検査し、実在する画像のパスを実況・+24h・+48hの順で返す。

    3つとも、root(リポジトリ直下)の配下の相対パスで、実在するファイルであること。絶対パス・「..」を含むパスは無効。
    解決後(シンボリックリンクを辿った後)のパスがroot配下にあることも確認する。1つでも不備ならNone。
    """
    if not isinstance(images, dict) or set(images) != set(WEATHER_MAP_STEPS):
        return None
    root_resolved = Path(root).resolve()
    out = []
    for step in WEATHER_MAP_STEPS:
        rel = images[step]
        if not isinstance(rel, str) or not rel.strip():
            return None
        pure = Path(rel)
        if pure.is_absolute() or pure.drive or pure.anchor or ".." in pure.parts or rel.startswith(("/", "\\")):
            return None
        resolved = (root_resolved / pure).resolve()
        if not resolved.is_relative_to(root_resolved) or not resolved.is_file():
            return None
        out.append(resolved)
    return out


def load_weather_map_commentary(path: Path = WEATHER_MAP_COMMENTARY_PATH, root: Path = DATA_ROOT
                                ) -> tuple[str | None, datetime | None, list[Path] | None]:
    """解説JSONを読み、(本文, based_on, 画像パス3枚)を返す。

    ファイル無し・壊れ・スキーマ違い・based_on不備は(None, None, None)。based_onが読めて本文や画像だけ不備のとき
    (/1を含む)は、その部分だけNoneにして「最終更新」を理由に添えられるようにする。
    画像パスはschema /2で、3枚とも検査を通ったときだけ返す(_commentary_image_paths)。
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        schema = data.get("schema") if isinstance(data, dict) else None
        if schema != WEATHER_MAP_COMMENTARY_SCHEMA and schema not in WEATHER_MAP_COMMENTARY_LEGACY_SCHEMAS:
            return None, None, None
        based_on = datetime.fromisoformat(str(data.get("based_on")))
    except (OSError, ValueError, TypeError):
        return None, None, None
    if based_on.tzinfo is None:
        return None, None, None
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        text = None
    images = _commentary_image_paths(data.get("images"), root) if schema == WEATHER_MAP_COMMENTARY_SCHEMA else None
    return text, based_on, images


def _valid_commentary(now: datetime, commentary_path: Path | None, root: Path):
    """解説が有効(schema /2・based_onが期限内・画像3枚が実在)なら(本文, based_on, 画像パス)、そうでなければNone。"""
    text, based_on, images = load_weather_map_commentary(commentary_path or WEATHER_MAP_COMMENTARY_PATH, root)
    if text is None or based_on is None or images is None:
        return None
    if not 0 <= (now - based_on).total_seconds() / 3600 <= WEATHER_MAP_COMMENTARY_MAX_AGE_HOURS:
        return None
    return text, based_on, images


def collect_weather_map(now: datetime, commentary_path: Path | None = None, root: Path = DATA_ROOT
                        ) -> tuple[list[Path], datetime | None]:
    """表示する天気図の画像と取得時刻を返す。解説が有効なら気象庁へ取得に行かず、解説の元にした画像を使う
    (解説と図の時刻がずれないようにするため)。無効なら従来どおり取得する。"""
    valid = _valid_commentary(now, commentary_path, root)
    if valid is not None:
        print("[天気図] 解説(weather_map_commentary.json)が有効なため、再取得せず解説の元にした画像を使います")
        return valid[2], valid[1]
    paths = fetch_jma_weather_map()
    return paths, read_weather_map_fetched_at()


def render_weather_map_section(image_paths: list, now: datetime, commentary_path: Path | None = None,
                               fetched_at: datetime | None = None, root: Path = DATA_ROOT) -> str:
    valid = _valid_commentary(now, commentary_path, root)
    if valid is not None:
        text, based_on, image_paths = valid
        fetched_at = based_on  # 解説の元にした画像の取得時刻
    elif not image_paths:
        return ""

    root_resolved = Path(root).resolve()
    cards = []
    for p in image_paths:
        step = p.stem.rsplit("_", 1)[-1]
        label = _WEATHER_MAP_STEP_LABELS.get(step, step)
        try:
            rel_src = p.relative_to(root).as_posix()
        except ValueError:
            rel_src = p.resolve().relative_to(root_resolved).as_posix()
        cards.append(f"""
          <figure class="wmap-card">
            <img src="{html.escape(rel_src)}" alt="JMA地上天気図({html.escape(label)})" loading="lazy">
            <figcaption>{html.escape(label)}</figcaption>
          </figure>""")

    if valid is not None:
        label = based_on.astimezone(JST).strftime("%Y-%m-%d %H:%M")
        commentary_html = (
            f'<p class="wmap-commentary">{html.escape(text)}</p>'
            f'<p class="wmap-caveat">{html.escape(label)} 取得の天気図をもとに記述した解説です。</p>'
        )
    else:
        _, based_on, _ = load_weather_map_commentary(commentary_path or WEATHER_MAP_COMMENTARY_PATH, root)
        suffix = f"(最終更新 {based_on.astimezone(JST).strftime('%Y-%m-%d %H時')})" if based_on else ""
        commentary_html = f'<p class="wmap-caveat">解説文は未更新のため表示していません{html.escape(suffix)}</p>'

    fetched_html = ""
    if fetched_at is not None:
        fetched_html = f'<p class="wmap-caveat">天気図の取得時刻: {html.escape(fetched_at.astimezone(JST).strftime("%Y-%m-%d %H:%M"))}</p>'

    return f"""
      <div class="wmap-block">
        <h3>地上天気図(気象庁)</h3>
        <div class="wmap-row">{"".join(cards)}</div>
        {fetched_html}
        {commentary_html}
        <p class="wmap-caveat">出典: 気象庁ホームページ(https://www.jma.go.jp/bosai/weather_map/)。</p>
      </div>"""


SRC_LINE = "{m}月{d}日時点 ・ ホシビヨリ(予報: Open-Meteo)"   # 地点の表の下の 1 行(ページの共通の決まり 4。2026-12-20)
MAX_BYTES = 2_500_000      # 1 ファイルの上限(ページの共通の決まり 7。biyori-concierge docs/page-style.md。2026-12-24 に 1_500_000 から上げた)
MAX_DATA_URIS = 150
IMG_DROP_NOTE = f"ページの重さの上限({MAX_BYTES / 1_000_000:g}MB)のため、次の画像を省きました: {{caps}}。"      # 数は MAX_BYTES から
_IMG_RE = re.compile(r'<img src="([^"]+)" alt="([^"]*)"')
_IMG_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
SHRINK_STEPS = ((1.0, 80), (0.8, 70), (0.65, 60), (0.5, 50))   # 重さの上限を超えたときに縮める段 (倍率, JPEG の画質)。2026-12-20 本人の決定 4
_DATA_IMG_RE = re.compile(r'<img src="data:([^;"]+);base64,([^"]+)" data-src="([^"]*)" alt="([^"]*)"')
_HIMAWARI_FIG_RE = re.compile(r'\s*<figure class="wmap-card">\s*<img src="data:[^"]*" data-src="[^"]*" alt="気象衛星ひまわり[^"]*"[^>]*>'
                              r'\s*<figcaption>(.*?)<br>.*?</figure>', re.S)


def embed_images(page: str, root: Path = DATA_ROOT) -> str:
    """相対パスの <img>(天気図・ひまわり)を data: URI にして 1 ファイルにする(ページの共通の決まり 6。2026-12-20 本人の決定)。
    元の相対パスは data-src に残す(週末ページが天気図を照合するため)。読めない・種類の分からない画像はそのまま。"""
    import base64

    def sub(m):
        src, alt = m.group(1), m.group(2)
        if src.startswith(("data:", "http:", "https:", "//")):
            return m.group(0)
        p = Path(root) / html.unescape(src)
        mime = _IMG_MIME.get(p.suffix.lower())
        if not mime or not p.is_file():
            return m.group(0)
        data = base64.b64encode(p.read_bytes()).decode("ascii")
        return f'<img src="data:{mime};base64,{data}" data-src="{src}" alt="{alt}"'
    return _IMG_RE.sub(sub, page)


def page_weight(page: str) -> tuple[int, int]:
    """(UTF-8 のバイト数, data: URI の数)。scripts/weekend_page.page_weight と同じ数え方。"""
    return len(page.encode("utf-8")), page.count('="data:')


def _fits(page: str) -> bool:
    size, n = page_weight(page)
    return size <= MAX_BYTES and n <= MAX_DATA_URIS


def _shrink_bytes(raw: bytes, scale: float, quality: int) -> bytes | None:
    """画像を縮めた JPEG にする(Pillow)。読めない画像は None(縮めずに、今までどおり外す方へ回す)。"""
    try:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(raw)) as im:
            im.load()
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            elif im.mode != "RGB":
                im = im.convert("RGB")
            if scale < 1.0:
                im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
            out = BytesIO()
            im.save(out, "JPEG", quality=quality, optimize=True)
            return out.getvalue()
    except Exception:
        return None


def shrink_images(page: str) -> tuple[str, list[str]]:
    """重さの上限を超えたら、埋め込んだ画像を縮めて(大きさ・画質を下げた JPEG にして)入れ直す(2026-12-20 本人の決定 4)。
    ひまわりを先に、天気図はあとに、SHRINK_STEPS の段を順に強めて、上限に入ったところで止める。元より重くなる画像・読めない画像は
    そのまま。data-src(元の相対パス)は変えない。縮めた画像は中身が同じなので注記しない。返り値は (ページ, 縮めた画像の alt)。"""
    import base64
    if _fits(page):
        return page, []
    originals, himawari = {}, set()
    for m in _DATA_IMG_RE.finditer(page):
        originals.setdefault(m.group(3), (m.group(1), base64.b64decode(m.group(2))))
        if html.unescape(m.group(4)).startswith("気象衛星ひまわり"):
            himawari.add(m.group(3))
    groups = ([s for s in originals if s in himawari], [s for s in originals if s not in himawari])
    chosen, trial = {}, page
    for group in groups:
        for scale, quality in SHRINK_STEPS:
            for src in group:
                small = _shrink_bytes(originals[src][1], scale, quality)
                if small is not None and len(small) < len(originals[src][1]):
                    chosen[src] = small

            def sub(m):
                src = m.group(3)
                if src not in chosen:
                    return m.group(0)
                data = base64.b64encode(chosen[src]).decode("ascii")
                return f'<img src="data:image/jpeg;base64,{data}" data-src="{src}" alt="{m.group(4)}"'
            trial = _DATA_IMG_RE.sub(sub, page)
            if _fits(trial):
                return trial, [m.group(4) for m in _DATA_IMG_RE.finditer(trial) if m.group(3) in chosen]
    return trial if chosen else page, [m.group(4) for m in _DATA_IMG_RE.finditer(trial if chosen else page) if m.group(3) in chosen]


def fit_weight(page: str) -> tuple[str, list[str]]:
    """重さの上限を超えたら、まず画像を縮めて入れ直す(shrink_images)。それでも超えるときだけ、ひまわりの画像をページの上から
    (古いコマから)外し、外した所と出典の欄に注記する。天気図は外さない(週末ページの照合に 3 枚とも要る)。
    返り値は (ページ, 外した画像の見出し)。"""
    page, _ = shrink_images(page)
    dropped, at = [], None
    while True:
        size, n = page_weight(page)
        if size <= MAX_BYTES and n <= MAX_DATA_URIS:
            break
        m = _HIMAWARI_FIG_RE.search(page)
        if not m:
            break
        dropped.append(html.unescape(m.group(1)))
        at = m.start() if at is None else min(at, m.start())
        page = page[:m.start()] + page[m.end():]
    if dropped:
        note = html.escape(IMG_DROP_NOTE.format(caps="・".join(dropped)))
        page = page[:at] + f'<p class="wmap-caveat" style="grid-column:1/-1">※ {note}</p>' + page[at:]
        page = page.replace('<details><summary>出典・データについて</summary>',
                            f'<details><summary>出典・データについて</summary>\n    <p class="attribution">{note}</p>', 1)
    return page, dropped


def render_tier2(tier2_casual, tier2_hardcore, msm_index, msm_nights_count: int, casual_weather_note: str = "",
                  weather_map_html: str = "", night_view_items: list[dict] | None = None,
                  stars_mode: bool = False, real_maps: dict | None = None, src_line: str = "") -> str:
    if msm_nights_count == 0:
        if msm_index is None:
            empty_note = "現在、直近の精密予報(MSM)圏内に候補夜がありません。JMA MSMは起点から約78時間程度をカバーするため、日を改めて実行すると近い夜から精密予報に切り替わる見込みです。"
        else:
            empty_note = f"精密予報(MSM)圏内の候補夜まであと約{msm_index}日です。"
    else:
        empty_note = (f"精密予報(MSM)圏内に{msm_nights_count}夜ありますが、条件(視界遮蔽雲量など)を満たす"
                       "候補地点が見つかりませんでした。3段目(計画用)の見込み情報もあわせてご確認ください。")

    panels = {k: (real_maps or {}).get(k) for k in ("casual", "hardcore")}
    numbers = (real_maps or {}).get("numbers") or {}
    if real_maps and "all" in real_maps:
        # 1 枚の地図(2026-12-11): カードのある最初のコースの枠に置き、もう一方のコースは枠を置かない
        first = "casual" if tier2_casual or not tier2_hardcore else "hardcore"
        panels = {k: (real_maps["all"] if k == first else "") for k in ("casual", "hardcore")}
    casual_html = render_candidate_group(
        tier2_casual, f"気軽コース TOP{len(tier2_casual) or TOP_N_TIER2}",
        f"東京から直線距離{CASUAL_RADIUS_KM:.0f}km圏内(車で概ね4〜5時間の目安)・離島や本格的な登山・"
        "リフト等の交通機関を要する地点は除く。",
        empty_note, weather_note=casual_weather_note, stars_mode=stars_mode,
        map_panel=panels["casual"], sea=(real_maps or {}).get("sea"), numbers=numbers.get("casual"),
    )
    hardcore_html = render_candidate_group(
        tier2_hardcore, f"硬派コース TOP{len(tier2_hardcore) or TOP_N_TIER2}",
        ("距離・アクセス方法を問わず、条件(雲・月・光害)だけで見た全国TOP。遠征・離島渡航が前提の地点も含む(登山が必要な地点は、頼まれたときだけ入れる)。"
         if stars_mode else
         "距離・アクセス方法を問わず、条件(月・地形・光害)だけで見た全国TOP。遠征・離島渡航が前提の地点も含む(登山が必要な地点は、頼まれたときだけ入れる)。"),
        empty_note, stars_mode=stars_mode,
        map_panel=panels["hardcore"], sea=(real_maps or {}).get("sea"), numbers=numbers.get("hardcore"),
        number_note=NUMBER_NOTE if has_shared_site(tier2_casual, tier2_hardcore, real_maps) else "",
    )
    # 星空・星座モードでも夜景系は候補から除外する(別枠の「星空観賞向き」も天の川向けの文面のため出さない)
    night_view_html = "" if stars_mode else render_night_view_group(night_view_items or [])

    # 2026-12-20(ページの共通の決まり 5「結論 → 地図 → カード → 注意 → 出典」): 地図と地点の表(カード)を先に、天気の概況(天気図・ひまわり)はそのあと。
    # 地点の表の下に「○月○日時点 ・ ホシビヨリ(予報: Open-Meteo)」(共通の決まり 4)
    src_html = f'<p class="srcline">{html.escape(src_line)}</p>' if src_line else ""
    return f"""
    <section class="tier tier2">
      <div class="tier-label">2</div>
      <h2>直近・行動用 &mdash; 精密予報(MSM)圏内</h2>
      {casual_html}{src_html if tier2_casual else ""}
      {hardcore_html}{src_html if tier2_hardcore else ""}
      {night_view_html}
      {weather_map_html}
    </section>"""


TIER3_CLOUD_EMPTY = "雲が多い予報のため、条件を満たす候補地点が見つかりませんでした。"   # 2026-12-12 昼(利用者の決定 2)


def render_tier3(tier3_nights, outlooks_by_date, night_icons, msm_index, stars_mode: bool = False,
                 regimes: dict | None = None, cloud_picks: dict | None = None,
                 cloud_values: dict | None = None) -> str:
    """cloud_picks(2026-12-12 昼。利用者の決定 2。--map real のときだけ): calendar_cloud_picks の返り値。
    その夜は、先頭に出す地点を地図と同じ選び方(雲が少ない地点)にする。候補はあるが雲が少ない地点が無い夜は
    TIER3_CLOUD_EMPTY。渡さない(None)ときと、cloud_picks に無い夜は、今までと同じ。
    cloud_values(2026-12-12 朝。利用者の決定): calendar_cloud_values の返り値。雲で選んだ夜の地点は、参考晴天率の代わりに
    カードと同じ「地図の雲 約○%」を出す。値が無い地点・夜は今までと同じ。"""
    if msm_index is None:
        msm_note = "現在の精密予報(MSM)圏内: 該当なし(直近14夜すべて対象)"
    elif msm_index == 0:
        msm_note = "精密予報(MSM)圏内: 今夜から"
    else:
        msm_note = f"精密予報(MSM)圏内まで: あと約{msm_index}日"

    cols = []
    for n in tier3_nights:
        icon = night_icons[n.night_date]
        day_outlooks = outlooks_by_date.get(n.night_date, [])[:2]
        by_cloud = cloud_picks is not None and n.night_date in cloud_picks
        if by_cloud and day_outlooks:
            day_outlooks = cloud_picks[n.night_date][:2]
        if n.window_start is None:
            body = '<p class="cal-empty">この夜は無月時間帯が確保できず、候補地点の評価を省略しています。</p>'
        elif by_cloud and outlooks_by_date.get(n.night_date) and not day_outlooks:
            body = f'<p class="cal-empty">{html.escape(TIER3_CLOUD_EMPTY)}</p>'
        elif not day_outlooks:
            body = '<p class="cal-empty">条件(光害・地形)を満たす候補地点が見つかりませんでした。</p>'
            if stars_mode:
                body = body.replace("光害・地形", "光害")
        else:
            items = []
            night_values = (cloud_values or {}).get(n.night_date, {}) if by_cloud else {}
            for o in day_outlooks:
                origin_label = ORIGIN_LABELS.get(o.origin, o.origin)
                if night_values.get(o.site_name) is not None:
                    clear_note = f"地図の雲 約{night_values[o.site_name]:.0f}%"
                else:
                    clear_note = f"参考晴天率 約{o.clear_sky_pct:.0f}%" if o.clear_sky_pct is not None else "晴天率データなし"
                items.append(f"""
                  <li>
                    <div class="cal-site-name">{html.escape(o.site_name)}<span class="cal-site-muni">（{html.escape(o.municipality)}）</span>{_access_badge(o)}</div>
                    <div class="cal-site-badge">{html.escape(origin_label)}{"" if stars_mode else f" ・ スコア{o.score:.0f}"}</div>
                    <div class="cal-chance">→ 晴れれば {fmt_range(o.visible_start, o.visible_end)} にチャンス（{clear_note}）</div>
                  </li>""")
            body = f'<ul class="cal-list">{"".join(items)}</ul>'

        cols.append(f"""
          <div class="cal-col">
            <div class="cal-date">{n.night_date.strftime('%m/%d')}<span class="cal-weekday">({['月','火','水','木','金','土','日'][n.night_date.weekday()]})</span></div>
            <div class="cal-icon">{icon}</div>
            <div class="cal-moonfree">{f'無月{n.moon_free_hours:.1f}h' if n.window_start else '&mdash;'}</div>
            {f'<div class="cal-moonfree">{html.escape(ECMWF_ONLY_NOTE)}</div>' if (regimes or {}).get(n.night_date) == "ECMWF" else ""}
            {body}
          </div>""")

    return f"""
    <section class="tier tier3">
      <div class="tier-label">3</div>
      <h2>計画用 &mdash; 見込み(ECMWF圏内)カレンダー</h2>
      <p class="msm-note">{html.escape(msm_note)}</p>
      <div class="calendar-scroll"><div class="calendar-row">{"".join(cols)}</div></div>
    </section>"""


def render_html(target, generated_at, all_nights, night_icons, regimes, msm_index, msm_nights_count,
                 tier2_casual, tier2_hardcore, casual_weather_note, sky_guide,
                 tier3_nights, outlooks_by_date, summary_text, weather_map_html: str = "",
                 night_view_items: list[dict] | None = None, fetch_warning_html: str = "",
                 target_mode: str = DEFAULT_TARGET_MODE, few_results_note: bool = False,
                 winter_bands: dict | None = None, real_maps: dict | None = None,
                 tier3_cloud: dict | None = None, tier3_cloud_values: dict | None = None, show: dict | None = None) -> str:
    stars_mode = target_mode == "stars"
    lp_notice_html = (f'<p class="wmap-caveat">光害の入力: Black Marble由来の相対指数。'
                      f'{html.escape(BM_RELATIVE_NOTE)} 足切りの仮閾値は ALR {BM_ALR_THRESHOLD}'
                      f'(以前の判定と同じ件数が通る値。論文の目安値ではありません)。'
                      f'{html.escape(BM_RANK_NOTE)}</p>')
    lp_attribution = html.escape(BM_CITATION)
    tier1 = render_tier1(all_nights, night_icons, summary_text, sky_guide, winter_bands, show)
    tier2 = render_tier2(tier2_casual, tier2_hardcore, msm_index, msm_nights_count, casual_weather_note,
                          weather_map_html, night_view_items, stars_mode, real_maps,
                          src_line=SRC_LINE.format(m=generated_at.month, d=generated_at.day))
    tier3 = render_tier3(tier3_nights, outlooks_by_date, night_icons, msm_index, stars_mode, regimes, tier3_cloud,
                         tier3_cloud_values)
    if stars_mode:
        mode_title = "星の日和 探索レポート(星空・星座モード)"
        target_line = ("星空・星座モード ・ 天の川は対象外(銀河中心の高度・方角・地形は条件にしていません。"
                       "雲・月・光害・暗い時間帯だけで選んでいます)")
    else:
        mode_title = "星の日和 探索レポート"
        target_line = f"対象天体: {html.escape(target.name)}"
    few_note_html = ('<p class="wmap-caveat">候補が少ない場合は <code>--target stars</code> で星空・星座向けの候補を探せます。</p>'
                     if few_results_note else "")

    return f"""<!doctype html>
<html lang="ja" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{mode_title}</title>
<style>
{CSS}
</style>
</head>
<body>
<div class="wrap">
  <header class="page-header">
    <div class="eyebrow">hoshibiyori 探索モード</div>
    <h1>{mode_title}</h1>
    <p class="target-line">{target_line} ・ 生成日時: {generated_at.strftime('%Y-%m-%d %H:%M')} JST</p>
  </header>
  {fetch_warning_html}{lp_notice_html}
  {tier1}
  {tier2}
  {tier3}
  {few_note_html}
  <footer class="page-footer">
    <details><summary>出典・データについて</summary>
    <p class="attribution">出典・データ提供:
    気象予報 <a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a>(<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>、気象庁MSM・ECMWF IFSの数値予報を配信。雲量を加工して視界遮蔽雲量を算出) ・
    地形 <a href="https://maps.gsi.go.jp/development/ichiran.html">国土地理院 地理院タイル(標高タイル)</a>を加工して作成 ・
    {lp_attribution} ・
    天気図 出典：気象庁ホームページ (<a href="https://www.jma.go.jp/bosai/weather_map/">https://www.jma.go.jp/bosai/weather_map/</a>) ・
    気象衛星ひまわり画像 出典：気象庁ホームページ (<a href="https://www.jma.go.jp/bosai/map.html">https://www.jma.go.jp/bosai/map.html</a>) ・
    候補地点・地名 © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>(<a href="https://opendatacommons.org/licenses/odbl/">ODbL</a>) ・
    天体位置 JPL DE421 暦(Skyfield経由)。</p>
    <p class="attribution">本レポートは数値予報データを個人の星景撮影計画のために整理・表示したものであり、
    気象庁その他の機関による予報・警報ではありません。気圧面別の雲量は相対湿度からの近似値です。</p>
    </details>
  </footer>
</div>
</body>
</html>
"""


CSS = """
:root {
  --bg: #f5f2ea; --surface: #ffffff; --surface-alt: #ebe6d8;
  --text: #1c1e2e; --text-muted: #666a80; --border: #ddd6c4;
  --accent: #2E3A6B; --accent-soft: #E6E9F3; --gold: #a8752e;   /* 星の色(ページの共通の決まり 1。2026-12-20。もとは #3d3178) */
  --shadow: 0 1px 2px rgba(28,30,46,.06), 0 4px 14px rgba(28,30,46,.05);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #0e0f1c; --surface: #171a2c; --surface-alt: #1f2340;
    --text: #eae8f3; --text-muted: #9a9dbb; --border: #2b2f4d;
    --accent: #9AA8E0; --accent-soft: #262a4d; --gold: #dcae66;
    --shadow: 0 1px 2px rgba(0,0,0,.4), 0 6px 20px rgba(0,0,0,.35);
  }
}
/* 「Yu Gothic」などは「°」が全角幅で、あとに空白があるように見える(「56° )」)。「°」だけ字幅の狭いフォントで出す */
@font-face { font-family: "hb-degree"; src: local("Segoe UI"), local("Helvetica Neue"), local("Arial"), local("Roboto"); unicode-range: U+00B0; }
* { box-sizing: border-box; }
html, body { margin: 0; background: var(--bg); }
body {
  color: var(--text);
  font-family: "hb-degree", "Yu Gothic", "Hiragino Sans", "Meiryo", sans-serif;
  line-height: 1.6;
}
.mono { font-family: Consolas, "SF Mono", monospace; font-variant-numeric: tabular-nums; }
h1, h2, h3 { font-family: "Yu Mincho", "YuMincho", "Hiragino Mincho ProN", "MS Mincho", serif; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 28px 20px 80px; }

.page-header { border-bottom: 1px solid var(--border); padding-bottom: 18px; margin-bottom: 24px; }
.page-header .eyebrow { font-size: .72rem; letter-spacing: .14em; color: var(--text-muted); text-transform: uppercase; }
.page-header h1 { font-size: clamp(1.6rem, 4vw, 2.1rem); margin: 4px 0; }
.target-line { color: var(--text-muted); font-size: .88rem; margin: 0; }

.tier { position: relative; margin: 0 0 40px; padding: 20px 20px 20px 56px;
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px; box-shadow: var(--shadow); }
.tier-label {
  position: absolute; left: 14px; top: 20px; width: 30px; height: 30px; border-radius: 50%;
  background: var(--accent); color: #fff; display: flex; align-items: center; justify-content: center;
  font-family: Consolas, monospace; font-weight: 700; font-size: .95rem;
}
.tier h2 { font-size: 1.15rem; margin: 0 0 10px; }
.summary-text { color: var(--text); font-size: .92rem; background: var(--accent-soft); padding: 10px 14px; border-radius: 10px; }

.moon-timeline { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px; margin-top: 14px; }
.moon-tick { flex: 0 0 62px; text-align: center; }
.moon-date { font-size: .68rem; color: var(--text-muted); font-family: Consolas, monospace; }
.moon-icon { font-size: 1.4rem; margin: 2px 0; }
.moon-bar-track { height: 5px; background: var(--surface-alt); border-radius: 3px; overflow: hidden; }
.moon-bar-fill { height: 100%; background: var(--gold); }
.moon-detail { font-size: .62rem; color: var(--text-muted); margin-top: 2px; }

.empty-note { color: var(--text-muted); background: var(--surface-alt); padding: 12px 16px; border-radius: 10px; font-size: .9rem; }

.wmap-block { margin-bottom: 24px; padding: 14px 16px; background: var(--surface-alt); border-radius: 10px; }
.wmap-block h3 { font-size: .95rem; margin: 0 0 10px; }
.wmap-row { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 4px; }
.wmap-card { margin: 0; flex: 0 0 auto; text-align: center; }
.wmap-card img { display: block; width: 220px; max-width: 60vw; border: 1px solid var(--border); border-radius: 6px; background: #fff; }
.wmap-card figcaption { font-size: .72rem; color: var(--text-muted); margin-top: 4px; }
.wmap-commentary { font-size: .88rem; margin: 12px 0 6px; }
.wmap-caveat { font-size: .68rem; color: var(--text-muted); margin: 0; line-height: 1.5; }
.srcline { font-size: .72rem; color: var(--text-muted); margin: 6px 0 14px; }   /* 地点の表の下の「時点 ・ 発信元」(2026-12-20) */
.wmap-stale-warning {
  font-size: .82rem; font-weight: 700; margin: 0; padding: 8px 12px; line-height: 1.5;
  background: #fdecea; color: #8a2c1d; border: 1px solid #e5a79c; border-radius: 8px;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .wmap-stale-warning { background: #402320; color: #f3b3a4; border-color: #7a3a30; }
}
:root[data-theme="dark"] .wmap-stale-warning { background: #402320; color: #f3b3a4; border-color: #7a3a30; }

.cand-group { margin-bottom: 28px; }
.cand-group:last-child { margin-bottom: 0; }
.group-title { font-size: 1.02rem; margin: 0 0 4px; }
.group-note, .number-note { font-size: .78rem; color: var(--text-muted); margin: 0 0 12px; }
.weather-note { font-size: .85rem; color: var(--text); background: var(--accent-soft);
  padding: 8px 12px; border-radius: 8px; margin: 0 0 14px; }

.sky-guide { margin-bottom: 28px; padding-bottom: 24px; border-bottom: 1px solid var(--border); }
.sky-guide .guide-list { list-style: none; margin: 10px 0 0; padding: 14px 16px; display: grid; gap: 8px;
  font-size: .88rem; background: var(--surface-alt); border-radius: 10px; }
.guide-list b { color: var(--accent); }
.guide-slot { font-size: .88rem; margin: 14px 0 0; }

.tier2-layout { display: grid; grid-template-columns: 1fr 340px; gap: 20px; }
.cand-grid { display: grid; gap: 10px; }
.cand-card { display: grid; grid-template-columns: auto 1fr; gap: 14px;
  background: var(--surface-alt); border-radius: 10px; padding: 12px 14px; }
.cand-rank { font-family: Consolas, monospace; font-weight: 700; font-size: 1.1rem; color: var(--accent); padding-top: 2px; }
.cand-body h3 { font-size: 1rem; margin: 0 0 4px; }
.cand-muni { font-size: .78rem; color: var(--text-muted); font-family: "Yu Gothic", sans-serif; font-weight: 400; }
.cand-badges { display: flex; gap: 6px; margin-bottom: 6px; flex-wrap: wrap; }
.badge { font-size: .68rem; padding: 2px 8px; border-radius: 999px; }
.badge.score { background: var(--accent); color: #fff; font-family: Consolas, monospace; }
.badge.origin { background: var(--surface); border: 1px solid var(--border); color: var(--text-muted); }
.badge.dist { background: var(--surface); border: 1px solid var(--border); color: var(--gold); font-family: Consolas, monospace; }
.badge.nv { background: var(--gold); color: #fff; }
.badge.position { background: var(--surface); border: 1px dashed var(--text-muted); color: var(--text); }
.badge.access, .badge.winter, .badge.sitenote { background: #7A2E1D; color: #fff; }
.nv-group .cand-rank { font-size: 1.2rem; }
.cand-stats { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 12px; margin: 0 0 8px; font-size: .8rem; }
.cand-stats dt { color: var(--text-muted); display: inline; }
.cand-stats dd { display: inline; margin: 0 0 0 4px; }
.cand-stats div { grid-column: span 1; }
.btn-maps { display: inline-block; font-size: .78rem; padding: 6px 12px; border-radius: 8px;
  background: var(--accent); color: #fff; text-decoration: none; }

.map-panel { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.schema-map { width: 100%; max-width: 320px; border: 1px solid var(--border); border-radius: 10px; background: var(--surface-alt); }
.map-bg { fill: var(--surface-alt); }
.grid-line { stroke: var(--border); stroke-width: 1; }
.ref-dot { fill: var(--text-muted); }
.ref-label { font-size: 9px; fill: var(--text-muted); font-family: "Yu Gothic", sans-serif; }
.pin-link { cursor: pointer; }
.pin { fill: var(--accent); stroke: var(--surface); stroke-width: 1.5; }
.pin-num { font-size: 9px; fill: #fff; text-anchor: middle; font-family: Consolas, monospace; font-weight: 700; }
.map-caption { font-size: .7rem; color: var(--text-muted); text-align: center; margin: 0; }

.msm-note { font-size: .82rem; color: var(--accent); background: var(--accent-soft); display: inline-block;
  padding: 4px 12px; border-radius: 999px; margin: 0 0 14px; }
.calendar-scroll { overflow-x: auto; }
.calendar-row { display: flex; gap: 10px; min-width: max-content; padding-bottom: 8px; }
.cal-col { flex: 0 0 190px; background: var(--surface-alt); border-radius: 10px; padding: 12px; }
.cal-date { font-family: Consolas, monospace; font-weight: 700; font-size: .95rem; }
.cal-weekday { font-weight: 400; color: var(--text-muted); font-size: .75rem; margin-left: 4px; }
.cal-icon { font-size: 1.5rem; margin: 4px 0; }
.cal-moonfree { font-size: .7rem; color: var(--text-muted); margin-bottom: 8px; font-family: Consolas, monospace; }
.cal-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.cal-list li { border-top: 1px solid var(--border); padding-top: 8px; }
.cal-site-name { font-size: .85rem; font-weight: 700; }
.cal-site-muni { font-size: .68rem; color: var(--text-muted); font-weight: 400; }
.cal-site-badge { font-size: .65rem; color: var(--accent); margin: 2px 0 4px; }
.cal-chance { font-size: .72rem; color: var(--text); }
.cal-empty { font-size: .78rem; color: var(--text-muted); }

.page-footer { margin-top: 30px; padding-top: 16px; border-top: 1px solid var(--border);
  font-size: .74rem; color: var(--text-muted); }

@media (max-width: 820px) {
  .tier2-layout { grid-template-columns: 1fr; }
  .map-panel { order: -1; }
}
"""


if __name__ == "__main__":
    sys.exit(main())
