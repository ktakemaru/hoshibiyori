"""「この時期の見どころ」(季節の星座・星団・惑星・流星群)の値を作る。2026-11-24 追加。

- 文ではなく値(dict)を返す。文にするのは generate_report.render_sky_guide(あとで JSON にも出せるようにするため)。
- 基準の地点・平らな地平線の目安で、地形・雲は見ない。候補の選び方・順位・スコアには使わない。
- 対象は step1_astronomy/targets.json(星・星団など。座標の出どころは各項目の source)、惑星は de421.bsp、
  流星群は step1_astronomy/meteor_showers.json。
- 並べ方は「惑星 → 1等星を含む対象 → 今が季節(その時間帯の中で南中する)→ そのほか」。同じ中では targets.json の並び順。
  1等星を含む対象を先にするのは月の有無によらない(2026-11-29 から。以前は月明かりのある時間帯だけ)。人気の順は作らない。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
SHOWERS_PATH = ROOT / "step1_astronomy" / "meteor_showers.json"

SAMPLE_MIN = 15
EVENING_END_HOUR = 22          # 宵と夜半の境(仮の値)
MIDNIGHT_END_HOUR = 2          # 夜半と明け方の境(翌日。仮の値)
MAX_ITEMS_PER_SLOT = 4         # 時間帯ごとの件数の上限(仮の値)
# 1等星を含む対象と同じく先に並べる対象(1等星は含まないが、利用者の決定で同じ扱いにする。2026-11-29 決めてほしいこと 49)。
# 月の無い夏の夜に、天の川銀河中心が1等星を含む星座に4件の枠を取られて見どころから消えていた
BRIGHT_LIKE_IDS = frozenset({"galactic_center"})
METEOR_DAYS_AHEAD = 30         # これ以内に極大がある流星群を出す(仮の値)
METEOR_TEXT_NIGHTS = 3         # 「活動期間中」と書くのは、極大の夜の前後この夜数まで(利用者の決定 2026-12-17)
RADIANT_MIN_ALT_DEG = 20.0     # 放射点がこの高度以上の時間帯を出す(指示書の値)
NEXT_VISIBLE_MONTHS = 12       # 「次に見えるのは○月ごろ」を探す月数

# 夜空の暦の、月と惑星の事実(2026-12-17。どれも仮の値)
SKY_SUN_MAX_ALT_DEG = -6.0     # 惑星・月との接近を見る時間帯: 太陽がこれより低い間(市民薄明の終わり〜始まり。宵の明星が薄明のうちに沈むため)
MOON_NEAR_DEG = 5.0            # 月との離角がこれ以内なら「接近」
PLANET_MIN_ALT_DEG = 20.0      # 惑星がこの高度以上の時間帯を出す
MOON_PHASES = ("新月", "上弦", "満月", "下弦")      # skyfield の almanac.moon_phases の番号の順
NEAR_STAR_IDS = ("pleiades",)  # 1等星(targets.json の first_magnitude)のほかに、月との接近を見る対象(すばる)

SLOTS = (("evening", "宵"), ("midnight", "夜半"), ("dawn", "明け方"))
PLANETS = (("金星", "venus"), ("火星", "mars barycenter"), ("木星", "jupiter barycenter"), ("土星", "saturn barycenter"))
# 惑星の ID(--json-out の見どころで対象を見分けるため。2026-11-27)
PLANET_IDS = {"金星": "venus", "火星": "mars", "木星": "jupiter", "土星": "saturn"}
GUIDE_MIN_ALT_DEG = 15.0       # 「見える」の高度の基準(レポートと --json-out の見どころで共通。2026-11-27 に generate_report から移した)
UNVERIFIED_MARK = "未照合"      # targets.json の source にこの語がある対象は、座標を星表と照らしていない
FAINT_KINDS = ("星団", "星雲", "銀河", "天の川")

METEOR_CAVEAT = "理想の条件での目安で、実際に見える数はこれより少ない。突発的な増減は予測できない"      # --json-out の zhr に添える注意
# レポートと scripts/sky_events.py の文に添える注意(2026-12-24。本文の数は ZHR でなく、日本で見える数)
METEOR_CITY_NOTE = "街明かりがあると、ずっと少なくなります"
METEOR_SURGE_NOTE = "突発的な増減は予測できません"


@dataclass(frozen=True)
class Member:
    name: str
    az: tuple
    alt: tuple


def coordinates_unverified(target) -> bool:
    """座標を星表と照らしていない対象か(targets.json の source に「未照合」と書いた対象。2026-11-24 に足した19件)。"""
    return UNVERIFIED_MARK in (target.source or "")


def _utc(ts, times):
    return ts.from_datetimes([t.astimezone(timezone.utc) for t in times])


def _grid(start: datetime, end: datetime, step_min: int = SAMPLE_MIN) -> list[datetime]:
    """start から刻みごと。終わりの時刻も必ず入れる。"""
    times, t = [], start
    while t < end:
        times.append(t)
        t += timedelta(minutes=step_min)
    times.append(end)
    return times


def night_slots(night_date: date, dark_start: datetime, dark_end: datetime) -> list[tuple[str, str, datetime, datetime]]:
    """宵(暗くなってから22時まで)・夜半(22時〜翌2時)・明け方(翌2時〜明るくなるまで)。暗い時間帯と重ならないものは出さない。"""
    midnight = datetime(night_date.year, night_date.month, night_date.day, tzinfo=JST) + timedelta(days=1)
    b1 = midnight - timedelta(hours=24 - EVENING_END_HOUR)
    b2 = midnight + timedelta(hours=MIDNIGHT_END_HOUR)
    bounds = [(dark_start, min(b1, dark_end)), (max(b1, dark_start), min(b2, dark_end)), (max(b2, dark_start), dark_end)]
    return [(key, label, a, b) for (key, label), (a, b) in zip(SLOTS, bounds) if a < b]


def _visible_range(times, az, alt, min_alt: float) -> dict | None:
    """高度 min_alt 以上の最初と最後の時刻、いちばん高い時刻(その時刻の方位・高度)。一度も無ければ None。"""
    idx = [i for i, a in enumerate(alt) if a >= min_alt]
    if not idx:
        return None
    k = max(idx, key=lambda i: alt[i])
    return {"start": times[idx[0]], "end": times[idx[-1]], "peak_time": times[k],
            "peak_az": float(az[k]), "peak_alt": float(alt[k])}


def display_time(dt: datetime) -> datetime:
    """見どころの表示の時刻(30分単位に丸める)。"""
    total = round((dt.hour * 60 + dt.minute + dt.second / 60) / 30) * 30
    return dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=total)


def _listed_range(times, az, alt, min_alt: float) -> dict | None:
    """時間帯の一覧に出す見える時間帯。表示の刻みより短いもの・丸めると始まりと終わりが同じになるものは None(月の区間と同じ決まり)。"""
    import winter_milkyway as wm
    r = _visible_range(times, az, alt, min_alt)
    if r is None or not wm.is_displayable(r["start"], r["end"], display_time(r["start"]), display_time(r["end"])):
        return None
    return r


def _transits_inside(alt) -> bool:
    """その時間帯の中で、いちばん高くなる時刻(南中)がある(端が最大なら、南中は時間帯の外)。"""
    k = max(range(len(alt)), key=lambda i: alt[i])
    return 0 < k < len(alt) - 1


def _planet_altaz(ts, eph, lat, lon, times):
    from skyfield.api import wgs84
    at = (eph["earth"] + wgs84.latlon(lat, lon, elevation_m=0.0)).at(_utc(ts, times))
    out = []
    for name, key in PLANETS:
        alt, az, _ = at.observe(eph[key]).apparent().altaz()
        out.append((name, az.degrees, alt.degrees))
    return out


def moonlit(ts, eph, lat, lon, times, phase_negligible_deg: float) -> list[bool]:
    """月が地平線の上にあり、新月に近くない時刻(explore の月の判定と同じ式)。"""
    from skyfield.api import wgs84
    at = (eph["earth"] + wgs84.latlon(lat, lon, elevation_m=0.0)).at(_utc(ts, times))
    moon = at.observe(eph["moon"]).apparent()
    alt = moon.altaz()[0].degrees
    phase = 180.0 - moon.separation_from(at.observe(eph["sun"]).apparent()).degrees
    return [bool(a > 0 and p < phase_negligible_deg) for a, p in zip(alt, phase)]


def slot_items(times, planets, targets, min_alt: float, moon_up: bool) -> list[dict]:
    """1つの時間帯の見どころ(最大 MAX_ITEMS_PER_SLOT 件。見える時間が短すぎる対象は、件数を数える前に外す)。planets: [(名前, 方位, 高度)]、targets: [(Target, 方位, 高度)]。"""
    items = []
    seen = []
    for name, az, alt in planets:
        r = _listed_range(times, az, alt, min_alt)
        if r is not None:
            seen.append({"id": PLANET_IDS[name], "name": name, "kind": "惑星", "faint_in_moonlight": False,
                         "coordinates_unverified": False, **r})
    if seen:
        items.append({"type": "planets", "name": "惑星", "in_season": None, "has_first_magnitude": True, "members": seen})

    groups: dict[str, dict] = {}
    for order, (target, az, alt) in enumerate(targets):
        r = _listed_range(times, az, alt, min_alt)
        if r is None:
            continue
        label = target.group or target.name
        g = groups.setdefault(label, {"type": "target", "name": label, "in_season": False, "has_first_magnitude": False,
                                      "members": [], "_order": order, "_bright": False})
        g["members"].append({"id": target.id, "name": target.name, "kind": target.kind,
                             "faint_in_moonlight": moon_up and target.kind in FAINT_KINDS,
                             "coordinates_unverified": coordinates_unverified(target), **r})
        g["in_season"] = g["in_season"] or _transits_inside(alt)
        g["has_first_magnitude"] = g["has_first_magnitude"] or target.first_magnitude
        g["_bright"] = g["_bright"] or target.first_magnitude or target.id in BRIGHT_LIKE_IDS
    # 1等星を含む対象を先にする(月の有無によらない。2026-11-29 利用者の決定。月の無い宵にオリオン座が4件から落ちていた)
    # 天の川銀河中心(BRIGHT_LIKE_IDS)も同じ扱い(決めてほしいこと 49)。出力の has_first_magnitude は本当の値のまま
    ordered = sorted(groups.values(), key=lambda g: (not g["_bright"], not g["in_season"], g["_order"]))
    for g in ordered:
        g.pop("_order")
        g.pop("_bright")
    return (items + ordered)[:MAX_ITEMS_PER_SLOT]


def _next_visible(ex, ts, eph, lat, lon, night_date: date, hidden_targets, hidden_planets, min_alt: float) -> dict[str, int]:
    """名前 → 次に見える月(各月15日の暗い時間帯に、一度でも高度 min_alt 以上に出る最初の月)。12か月で見つからなければ入れない。"""
    from sky_engine import altaz_at_time
    found: dict[str, int] = {}
    y, m = night_date.year, night_date.month
    for _ in range(NEXT_VISIBLE_MONTHS):
        if len(found) == len(hidden_targets) + len(hidden_planets):
            break
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        start, end = ex.find_astro_dark_events(ts, eph, lat, lon, datetime(y, m, 15, tzinfo=JST))
        if start is None or end is None:
            continue
        times = _grid(start, end, 30)
        t = _utc(ts, times)
        for target in hidden_targets:
            if target.name not in found and max(altaz_at_time(t, eph, lat, lon, 0.0, target)[1]) >= min_alt:
                found[target.name] = m
        if hidden_planets:
            for name, _az, alt in _planet_altaz(ts, eph, lat, lon, times):
                if name in hidden_planets and name not in found and max(alt) >= min_alt:
                    found[name] = m
    return found


# ---------- 流星群 ----------

def load_showers(path: Path = SHOWERS_PATH) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["showers"]


def active_period(shower: dict, peak_night: date) -> tuple[date, date] | None:
    """流星群の活動の期間(極大の夜 peak_night をはさむ年の日付)。出典のある値を持っていなければ None(推測で埋めない)。
    夜は日本時間の夕方に始まり、世界時では同じ日付のうちに終わるので、夜の始まりの日付とそのまま比べてよい。"""
    if not shower.get("active_from") or not shower.get("active_to"):
        return None

    def on(md: str, year: int) -> date:
        m, d = (int(x) for x in md.split("-"))
        return date(year, m, d)
    start = on(shower["active_from"], peak_night.year)
    if start > peak_night:
        start = on(shower["active_from"], peak_night.year - 1)
    end = on(shower["active_to"], peak_night.year)
    if end < peak_night:
        end = on(shower["active_to"], peak_night.year + 1)
    return start, end


def solar_longitude(ts, eph, dt: datetime) -> float:
    """太陽の黄経(度)。春分点は J2000(流星群の一覧の太陽黄経は2000.0年分点。国際流星機構の説明)。"""
    t = ts.from_datetime(dt.astimezone(timezone.utc))
    return float(eph["earth"].at(t).observe(eph["sun"]).apparent().ecliptic_latlon()[1].degrees)


def _signed(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def shower_peak(ts, eph, lon_deg: float, start: datetime, days: float) -> datetime | None:
    """start から days 日のあいだ(300日まで)に、太陽の黄経が lon_deg になる時刻(二分法)。無ければ None。"""
    if days > 300:
        raise ValueError("days は300以下(黄経が1周する手前まで)")
    end = start + timedelta(days=days)
    ahead = (lon_deg - solar_longitude(ts, eph, start)) % 360.0      # 太陽の黄経は1日に約1°ずつ増える
    if ahead > (solar_longitude(ts, eph, end) - solar_longitude(ts, eph, start)) % 360.0:
        return None
    a, b = start, end
    while (b - a) > timedelta(seconds=30):
        mid = a + (b - a) / 2
        if _signed(solar_longitude(ts, eph, mid) - lon_deg) < 0:
            a = mid
        else:
            b = mid
    return a


def japan_hourly_text(shower: dict, peak: datetime) -> str | None:
    """日本の暗い空で見える数の目安(「60」「15〜20」)。極大の年の値(year_hourly)があればそれ、無ければ japan_peak_hourly。どちらも無ければ None。"""
    value = (shower.get("year_hourly") or {}).get(str(peak.astimezone(JST).year), shower.get("japan_peak_hourly"))
    return None if value is None else str(value)


def upcoming_showers(ex, ts, eph, lat, lon, now: datetime, days: int = METEOR_DAYS_AHEAD) -> list[dict]:
    """これから days 日以内に極大がある流星群(極大の早い順)。"""
    import winter_milkyway as wm
    from catalog import Target
    from sky_engine import altaz_at_time
    out = []
    for s in load_showers():
        peak = shower_peak(ts, eph, s["solar_longitude_deg"], now, days)
        if peak is None:
            continue
        # 極大の夜: 放射点が高く出ている時間帯が、極大の時刻にいちばん近い夜(放射点が高く出る夜が無ければ、暗い時間帯が近い夜)
        radiant = Target(id=s["id"], name=s["name"], name_en="", ra_hours=s["radiant_ra_deg"] / 15.0,
                         dec_deg=s["radiant_dec_deg"], best_season="", best_months=[])
        best = None
        for d in (peak.date() - timedelta(days=1), peak.date()):
            start, end = ex.find_astro_dark_events(ts, eph, lat, lon, datetime(d.year, d.month, d.day, tzinfo=JST))
            if start is None or end is None:
                continue
            times = _grid(start, end)
            az, alt = altaz_at_time(_utc(ts, times), eph, lat, lon, 0.0, radiant)
            r = _visible_range(times, az, alt, RADIANT_MIN_ALT_DEG)
            lo, hi = (r["start"], r["end"]) if r else (start, end)
            key = (r is None, max(timedelta(0), lo - peak, peak - hi))
            if best is None or key < best[0]:
                best = (key, d, start, end, r)
        rec = {"id": s["id"], "name": s["name"], "peak_time": peak, "zhr": s["zhr"],
               "japan_peak_hourly": s.get("japan_peak_hourly"), "japan_hourly_text": japan_hourly_text(s, peak),
               "source": s["source"], "caveat": METEOR_CAVEAT,
               "night_date": None, "radiant_start": None, "radiant_end": None, "moon_up_intervals": [],
               "moon_illuminated_fraction": None}
        if best is not None:
            _key, d, start, end, r = best
            mid = ex.compute_moon_position(ts, eph, lat, lon, 0.0, start + (end - start) / 2)
            rec.update(night_date=d, radiant_start=r["start"] if r else None, radiant_end=r["end"] if r else None,
                       moon_up_intervals=[{"start": a, "end": b} for a, b in wm.moon_up_intervals(ts, eph, lat, lon, start, end)],
                       moon_illuminated_fraction=(1.0 + math.cos(math.radians(mid.phase_angle_deg))) / 2.0)
        out.append(rec)
    out.sort(key=lambda r: r["peak_time"])
    return out


def _noon(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 12, tzinfo=JST)


def moon_events(ts, eph, lat, lon, first: date, last: date) -> dict[date, dict]:
    """夜(その日の正午〜翌日の正午)ごとの、月の出・月の入り(時刻と方位)と、満月・新月・上弦・下弦の瞬間(あればその夜だけ)。
    月の出・入りがその間に無い夜は None。first〜last をまとめて 1 回だけ計算する。"""
    from skyfield import almanac
    from skyfield.api import wgs84
    topos = wgs84.latlon(lat, lon, elevation_m=0.0)
    t0, t1 = _utc(ts, [_noon(first)])[0], _utc(ts, [_noon(last) + timedelta(days=1)])[0]
    out = {first + timedelta(days=i): {"rise": None, "set": None, "phase_event": None} for i in range((last - first).days + 1)}
    night_of = lambda dt: (dt - timedelta(hours=12)).date()  # noqa: E731
    times, ups = almanac.find_discrete(t0, t1, almanac.risings_and_settings(eph, eph["moon"], topos))
    if len(ups):
        az = (eph["earth"] + topos).at(times).observe(eph["moon"]).apparent().altaz()[1].degrees
        for t, up, a in zip(times, ups, az):
            dt = t.utc_datetime().astimezone(JST)
            row = out.get(night_of(dt))
            if row is not None and row["rise" if up else "set"] is None:
                row["rise" if up else "set"] = {"time": dt, "az_deg": float(a)}
    times, codes = almanac.find_discrete(t0, t1, almanac.moon_phases(eph))
    for t, c in zip(times, codes):
        dt = t.utc_datetime().astimezone(JST)
        if night_of(dt) in out:
            out[night_of(dt)]["phase_event"] = {"name": MOON_PHASES[int(c)], "time": dt}
    return out


def night_planets(ts, eph, lat, lon, night_date: date, near_targets: list) -> dict:
    """その夜の、見える惑星(高度 PLANET_MIN_ALT_DEG 以上の時間帯)と、月との接近(惑星・すばる・1等星が離角 MOON_NEAR_DEG 以内)。
    太陽の高度が SKY_SUN_MAX_ALT_DEG より低い間だけを見る。接近は、月と相手の両方が地平線(平らな地平線)より上の時刻だけで、
    「いちばん近づく時刻」もその中で選ぶ(昼や地平線の下で近づく分は入らない)。"""
    from skyfield.api import Star, wgs84
    grid = _grid(_noon(night_date), _noon(night_date) + timedelta(days=1))
    at = (eph["earth"] + wgs84.latlon(lat, lon, elevation_m=0.0)).at(_utc(ts, grid))
    sun = at.observe(eph["sun"]).apparent().altaz()[0].degrees
    moon = at.observe(eph["moon"]).apparent()
    moon_alt = moon.altaz()[0].degrees
    dark = [i for i, a in enumerate(sun) if a < SKY_SUN_MAX_ALT_DEG]
    planets, near = [], []
    bodies = [(PLANET_IDS[name], name, "惑星", False, eph[key]) for name, key in PLANETS]
    bodies += [(x.id, x.name, x.kind or None, coordinates_unverified(x), Star(ra_hours=x.ra_hours, dec_degrees=x.dec_deg)) for x in near_targets]
    for id_, name, kind, unverified, body in bodies:
        pos = at.observe(body).apparent()
        alt, az, _ = pos.altaz()
        alt, az = alt.degrees, az.degrees
        if kind == "惑星" and dark:
            r = _visible_range([grid[i] for i in dark], [az[i] for i in dark], [alt[i] for i in dark], PLANET_MIN_ALT_DEG)
            if r and r["start"] < r["end"]:
                planets.append({"id": id_, "name": name, **r})
        sep = moon.separation_from(pos).degrees
        idx = [i for i in dark if alt[i] > 0 and moon_alt[i] > 0 and sep[i] <= MOON_NEAR_DEG]
        if idx:
            k = min(idx, key=lambda i: sep[i])
            near.append({"id": id_, "name": name, "kind": kind, "start": grid[idx[0]], "end": grid[idx[-1]], "closest_time": grid[k],
                         "separation_deg": float(sep[k]), "az_deg": float(az[k]), "alt_deg": float(alt[k]), "moon_alt_deg": float(moon_alt[k]),
                         "coordinates_unverified": unverified})
    near.sort(key=lambda x: (x["separation_deg"], x["id"]))
    return {"planets": planets, "moon_conjunctions": near}


def night_calendar(ex, ts, eph, lat, lon, nights: list[tuple], showers: list[dict]) -> dict:
    """夜空の暦(2026-12-16): 夜ごとの、月の条件と、極大・活動の期間が近い流星群の事実。地点・雲・順位によらない。通信しない。
    nights は (夜の日付, dark_start, dark_end) の並び(日付順)。showers は upcoming_showers の値(同じ流星群は、その極大の時刻と極大の夜を
    そのまま使う。now より前に極大が過ぎたものは showers に無いので、ここで同じ式で計算する)。

    載せるのは、極大の夜がその夜の前後 METEOR_DAYS_AHEAD 日以内の流星群と、その夜が活動の期間(active_period。出典は
    meteor_showers.json の active_source)に入っている流星群。「活動期間中」の文 active_text を付けるのは、active が真で、
    極大の夜の前後 METEOR_TEXT_NIGHTS 夜までの夜だけ(それより外の夜は、active が真でも文は None。2026-12-17)。
    期間が分からない流星群は active が None で、活動しているとは言えない。極大の夜からの日数は nights_from_peak(前は負、後は正)。
    2026-12-17 から、月の出・入りと満ち欠けの印(moon_events)、見える惑星と月との接近(night_planets)も入れる。
    2026-12-24 から、満月の瞬間が入る夜に、呼び名など(moon.full_moon)も入れる。"""
    import winter_milkyway as wm
    from catalog import Target, load_targets
    from sky_engine import altaz_at_time
    if not nights:
        return {}
    radiants = {s["id"]: Target(id=s["id"], name=s["name"], name_en="", ra_hours=s["radiant_ra_deg"] / 15.0,
                                dec_deg=s["radiant_dec_deg"], best_season="", best_months=[]) for s in load_showers()}
    first, last = nights[0][0], nights[-1][0]
    near = timedelta(days=METEOR_DAYS_AHEAD)
    periods = {s["id"]: s for s in load_showers()}
    known = {(s["id"], s["night_date"]): s for s in showers}
    start = datetime(first.year, first.month, first.day, tzinfo=JST) - near
    around = []
    for s in upcoming_showers(ex, ts, eph, lat, lon, start, (last - first).days + 2 * METEOR_DAYS_AHEAD + 1):
        around.append(known.get((s["id"], s["night_date"]), s))
    moon_of = moon_events(ts, eph, lat, lon, first, last)
    near_targets = [x for x in load_targets() if x.first_magnitude or x.id in NEAR_STAR_IDS]

    def full_moon_of(event: dict | None) -> dict | None:      # 満月の呼び名・距離・見る夜(2026-12-24。moon_names.py)
        import moon_names
        return moon_names.record(moon_names.full_moon_at(ts, eph, lat, lon, event["time"])) if event and event["name"] == "満月" else None
    out = {}
    for d, dark_start, dark_end in nights:
        if dark_start is None or dark_end is None:
            out[d] = None
            continue
        times = _grid(dark_start, dark_end)
        t = _utc(ts, times)
        mid = ex.compute_moon_position(ts, eph, lat, lon, 0.0, dark_start + (dark_end - dark_start) / 2)
        rows = []
        for s in around:
            if s["night_date"] is None:
                continue
            period = active_period(periods[s["id"]], s["night_date"])
            active = None if period is None else period[0] <= d <= period[1]
            if abs(s["night_date"] - d) > near and not active:
                continue
            peak_day = s["peak_time"].astimezone(JST).date()
            say_active = bool(active) and abs((d - s["night_date"]).days) <= METEOR_TEXT_NIGHTS
            az, alt = altaz_at_time(t, eph, lat, lon, 0.0, radiants[s["id"]])
            r = _visible_range(times, az, alt, RADIANT_MIN_ALT_DEG)
            rows.append({"id": s["id"], "name": s["name"], "peak_time": s["peak_time"], "peak_night_date": s["night_date"],
                         "nights_from_peak": (d - s["night_date"]).days, "zhr": s["zhr"], "caveat": s["caveat"], "source": s["source"],
                         "japan_peak_hourly": s["japan_peak_hourly"], "japan_hourly_text": s["japan_hourly_text"],
                         "radiant_start": r["start"] if r else None, "radiant_end": r["end"] if r else None,
                         "active": active, "active_start": period[0] if period else None, "active_end": period[1] if period else None,
                         "active_text": f"{s['name']}の活動期間中(極大は{peak_day.month}月{peak_day.day}日)" if say_active else None,
                         "active_source": periods[s["id"]].get("active_source")})
        rows.sort(key=lambda r: (abs(r["nights_from_peak"]), r["peak_time"]))
        out[d] = {"night_date": d, "dark_start": dark_start, "dark_end": dark_end,
                  "moon": {"illuminated_fraction": (1.0 + math.cos(math.radians(mid.phase_angle_deg))) / 2.0,
                           "up_intervals": [{"start": a, "end": b} for a, b in wm.moon_up_intervals(ts, eph, lat, lon, dark_start, dark_end)],
                           **moon_of[d], "full_moon": full_moon_of(moon_of[d]["phase_event"])},
                  **night_planets(ts, eph, lat, lon, d, near_targets),
                  "showers": rows}
    return out


def build(ex, ts, eph, lat: float, lon: float, night_date: date, dark_start: datetime | None, dark_end: datetime | None,
          now: datetime, min_alt: float, winter_band: dict | None = None, showers: list[dict] | None = None) -> dict:
    """見どころの値。ex は explore_hoshibiyori モジュール(天文薄明・月の計算を借りる)。
    showers を渡すと、その流星群の値をそのまま使う(--json-out で夜ごとに同じ計算を繰り返さないため。中身は
    upcoming_showers(ex, ts, eph, lat, lon, now) と同じもの。省略時は従来どおりここで計算する)。"""
    import winter_milkyway as wm
    from catalog import load_targets
    from sky_engine import altaz_at_time
    out = {"night_date": night_date, "min_alt_deg": min_alt, "slots": [], "not_visible": [],
           "showers": upcoming_showers(ex, ts, eph, lat, lon, now) if showers is None else showers,
           "winter_band": winter_band}
    if dark_start is None or dark_end is None:
        return out
    targets = load_targets()
    visible: set[str] = set()
    for key, label, start, end in night_slots(night_date, dark_start, dark_end):
        times = _grid(start, end)
        t = _utc(ts, times)
        planets = _planet_altaz(ts, eph, lat, lon, times)
        with_altaz = [(x, *altaz_at_time(t, eph, lat, lon, 0.0, x)) for x in targets]
        for name, _az, alt in planets:
            if max(alt) >= min_alt:
                visible.add(name)
        visible |= {x.name for x, _az, alt in with_altaz if max(alt) >= min_alt}
        moon_up = any(moonlit(ts, eph, lat, lon, times, ex.MOON_PHASE_NEGLIGIBLE_DEG))
        out["slots"].append({"key": key, "label": label, "start": start, "end": end, "moonlit": moon_up,
                             "moon_up_intervals": [{"start": a, "end": b}
                                                   for a, b in wm.moon_up_intervals(ts, eph, lat, lon, start, end)],
                             "items": slot_items(times, planets, with_altaz, min_alt, moon_up)})
    # 今夜は一度も見えない対象(組は、全部の対象が見えないときだけ組の名前で1つにまとめる)
    seen_groups = {x.group or x.name for x in targets if x.name in visible}
    hidden: dict[str, list] = {}
    for x in targets:
        if (x.group or x.name) not in seen_groups:
            hidden.setdefault(x.group or x.name, []).append(x)
    hidden_planets = [name for name, _ in PLANETS if name not in visible]
    nxt = _next_visible(ex, ts, eph, lat, lon, night_date, [x for g in hidden.values() for x in g], hidden_planets, min_alt)
    # ids・kinds・coordinates_unverified は --json-out 用(2026-11-27。レポートの文は name と next_month だけを使う)
    out["not_visible"] = [{"name": n, "next_month": nxt.get(n), "ids": [PLANET_IDS[n]], "kinds": ["惑星"],
                           "coordinates_unverified": False} for n in hidden_planets]
    for label, members in hidden.items():
        # 組の「次に見える」は、組の代表(組と同じ名前の対象、無ければ先頭)の月
        rep = next((x for x in members if x.name == label), members[0])
        out["not_visible"].append({"name": label, "next_month": nxt.get(rep.name), "ids": [x.id for x in members],
                                   "kinds": sorted({x.kind for x in members}),
                                   "coordinates_unverified": any(coordinates_unverified(x) for x in members)})
    return out
