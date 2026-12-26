"""満月の呼び名(○○ムーン)・スーパームーン・中秋の名月と十三夜。2026-12-24 追加。通信しない。

- 呼び名は英語圏のもので、天文学の用語ではない。出典: 神戸新聞 2019-12-18
  https://www.kobe-np.co.jp/news/sougou/201912/sp/0012969147.shtml?pg=amp
- 月は、満月の瞬間の日本時間の月。ハーベストムーンは秋分に最も近い満月(10月の満月が最も近い年は、9月の満月をコーンムーンと呼ぶ)。
  同じ月の 2 回目の満月はブルームーン。
- スーパームーンに天文学の正式な定義は無い。ここでは満月の瞬間の地心距離が SUPERMOON_KM 以内のもの(ホシビヨリの基準。仮の値)。
- 満月の瞬間が昼のときは、直前と直後の夜のうち近いほうを「見る夜」(view_night)とする。
- 地点選び・点数・順位には使わない。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
SUPERMOON_KM = 360000.0
SUPERMOON_NOTE = f"スーパームーンの基準はホシビヨリのもの(満月の瞬間の距離が{SUPERMOON_KM / 10000:.0f}万km以内)"
NAMES_NOTE = "呼び名は英語圏のもので、天文学の用語ではない"
HARVEST, CORN, BLUE = "ハーベストムーン", "コーンムーン", "ブルームーン"
MONTH_NAMES = {1: "ウルフムーン", 2: "スノームーン", 3: "ワームムーン", 4: "ピンクムーン", 5: "フラワームーン", 6: "ストロベリームーン",
               7: "バックムーン", 8: "スタージョンムーン", 9: HARVEST, 10: "ハンターズムーン", 11: "ビーバームーン", 12: "コールドムーン"}
# 月がその色に見えると誤解されやすい呼び名。必ずこの 1 文を付ける
COLOR_NOTES = {n: f"{n}は呼び名で、月がその色に見えるという意味ではありません" for n in ("ピンクムーン", "ストロベリームーン")}
# 中秋の名月と十三夜の日付。2027 年の新月(9/1・9/30)から数えた値。中秋の名月は国立天文台の暦Wikiの一覧と一致した(2026-12-26 に確認)。
# 十三夜の日付は、国立天文台の暦との照合は未了。表に無い年は出さない
TRADITIONAL = {2027: {"中秋の名月": date(2027, 9, 15), "十三夜": date(2027, 10, 12)}}


def _t(ts, dt: datetime):
    return ts.from_datetime(dt.astimezone(timezone.utc))


def full_moon_times(ts, eph, start: datetime, end: datetime) -> list[datetime]:
    """start〜end の満月の瞬間(日本時間)。"""
    from skyfield import almanac
    times, codes = almanac.find_discrete(_t(ts, start), _t(ts, end), almanac.moon_phases(eph))
    return [t.utc_datetime().astimezone(JST) for t, c in zip(times, codes) if int(c) == 2]


def distance_km(ts, eph, when: datetime) -> float:
    """地球の中心から月の中心までの距離。"""
    return float(eph["earth"].at(_t(ts, when)).observe(eph["moon"]).distance().km)


def autumn_equinox(ts, eph, year: int) -> datetime:
    from skyfield import almanac
    times, codes = almanac.find_discrete(_t(ts, datetime(year, 9, 1, tzinfo=JST)), _t(ts, datetime(year, 10, 15, tzinfo=JST)), almanac.seasons(eph))
    return next(t.utc_datetime().astimezone(JST) for t, c in zip(times, codes) if int(c) == 2)


def name_moons(times: list[datetime], equinox: datetime) -> list[list[str]]:
    """1 年分の満月の瞬間(日付順)の呼び名。ふつうは 1 つ。ハーベストムーンがその月の 2 回目なら、ブルームーンも並べる。"""
    harvest = min(times, key=lambda t: abs(t - equinox))
    out, seen = [], set()
    for t in times:
        second = t.month in seen
        seen.add(t.month)
        if t == harvest:
            names = [HARVEST] + ([BLUE] if second else [])
        elif second:
            names = [BLUE]
        else:
            names = [CORN if t.month == 9 else MONTH_NAMES[t.month]]
        out.append(names)
    return out


_YEARS: dict = {}       # 同じ年を 2 度計算しない((暦, 年) → 満月の並び)


def year_moons(ts, eph, year: int) -> list[dict]:
    """その年(日本時間)の満月の全部: 瞬間・距離・呼び名・スーパームーンか・その年でいちばん近い/遠いか。"""
    if (eph, year) not in _YEARS:
        _YEARS[(eph, year)] = _year_moons(ts, eph, year)
    return _YEARS[(eph, year)]


def _year_moons(ts, eph, year: int) -> list[dict]:
    times = full_moon_times(ts, eph, datetime(year, 1, 1, tzinfo=JST), datetime(year + 1, 1, 1, tzinfo=JST))
    km = [distance_km(ts, eph, t) for t in times]
    names = name_moons(times, autumn_equinox(ts, eph, year))
    return [{"time": t, "year": year, "names": n, "distance_km": k, "supermoon": k <= SUPERMOON_KM,
             "closest_of_year": k == min(km), "farthest_of_year": k == max(km)} for t, n, k in zip(times, names, km)]


def view_night(ts, eph, lat: float, lon: float, when: datetime) -> tuple[date, bool]:
    """(満月を見る夜の始まりの日付, 満月の瞬間が昼か)。昼なら、直前の夜(その日の日の出まで)と直後の夜(日の入りから)のうち近いほう。"""
    from skyfield import almanac
    from skyfield.api import wgs84
    day = datetime(when.year, when.month, when.day, tzinfo=JST)
    times, ups = almanac.find_discrete(_t(ts, day), _t(ts, day + timedelta(days=1)), almanac.sunrise_sunset(eph, wgs84.latlon(lat, lon)))
    at = {bool(u): t.utc_datetime().astimezone(JST) for t, u in zip(times, ups)}
    before = when.date() - timedelta(days=1)
    if when <= at[True]:
        return before, False
    if when >= at[False]:
        return when.date(), False
    return (before if when - at[True] <= at[False] - when else when.date()), True


def _seen(ts, eph, lat: float, lon: float, moon: dict) -> dict:
    """満月の値に、見る夜(view_night)・瞬間が昼か(in_daytime)・見る夜の月の出(rise: 時刻と方位)を足す。"""
    import sky_highlights as sh
    night, day = view_night(ts, eph, lat, lon, moon["time"])
    return dict(moon, view_night=night, in_daytime=day, rise=sh.moon_events(ts, eph, lat, lon, night, night)[night]["rise"])


def full_moon_at(ts, eph, lat: float, lon: float, when: datetime) -> dict:
    """瞬間が when(満月の時刻)の満月の値。"""
    moon = min(year_moons(ts, eph, when.astimezone(JST).year), key=lambda m: abs(m["time"] - when))
    return _seen(ts, eph, lat, lon, dict(moon, time=when))      # 時刻は渡された値のまま(探す範囲の違いで 1 秒未満ずれるため)


def full_moons(ts, eph, lat: float, lon: float, first: date, last: date) -> list[dict]:
    """見る夜が first〜last に入る満月(日付順)。値は full_moon_at と同じ。"""
    lo, hi = first - timedelta(days=1), last + timedelta(days=2)
    out = []
    for year in range(lo.year, hi.year + 1):
        for m in year_moons(ts, eph, year):
            if lo <= m["time"].date() <= hi:
                seen = _seen(ts, eph, lat, lon, m)
                if first <= seen["view_night"] <= last:
                    out.append(seen)
    return out


def traditional_moons(first: date, last: date) -> list[dict]:
    """first〜last の中秋の名月・十三夜(表にある年だけ)。"""
    return sorted(({"name": n, "date": d} for row in TRADITIONAL.values() for n, d in row.items() if first <= d <= last), key=lambda x: x["date"])


def labels(moon: dict, this_year: int | None = None) -> list[str]:
    """呼び名と、スーパームーン・その年でいちばん近い/遠い満月。this_year と同じ年なら「今年」と書く。"""
    out = list(moon["names"])
    if moon["supermoon"]:
        out.append("スーパームーン")
    head = "今年" if moon["year"] == this_year else f"{moon['year']}年で"
    if moon["closest_of_year"]:
        out.append(f"{head}いちばん近い満月")
    if moon["farthest_of_year"]:
        out.append(f"{head}いちばん遠い満月")
    return out


def color_note(names: list[str]) -> str | None:
    return next((COLOR_NOTES[n] for n in names if n in COLOR_NOTES), None)


def record(moon: dict) -> dict:
    """--json-out の暦(calendar[夜].moon.full_moon)に入れる値。"""
    return {"time": moon["time"], "names": moon["names"], "names_note": NAMES_NOTE, "color_note": color_note(moon["names"]),
            "distance_km": round(moon["distance_km"]), "supermoon": moon["supermoon"], "supermoon_max_km": SUPERMOON_KM,
            "closest_of_year": moon["closest_of_year"], "farthest_of_year": moon["farthest_of_year"],
            "view_night_date": moon["view_night"], "in_daytime": moon["in_daytime"], "rise": moon["rise"]}
