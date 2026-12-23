"""「天体ショー」(流星群・月と惑星などの接近・月の満ち欠け・ダイヤモンド富士)の値と、ふだんの答えに添える 1 文を作る。2026-12-24 追加。

- 値は今ある計算から取る(流星群 = sky_highlights.upcoming_showers、接近と満ち欠け = sky_highlights.night_calendar、
  満月の呼び名 = moon_names、富士山 = fuji_alignment)。ここで天文計算を二重に書かない。通信しない。
- 基準の地点・平らな地平線の目安で、地形・雲は見ない。地点選び・点数・順位には使わない。
- HTML にするのは generate_report.render_sky_show。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import fuji_alignment as fa
import moon_names as mn
import sky_highlights as sh

JST = timezone(timedelta(hours=9))
SHOW_NIGHTS = 14            # 枠に載せる夜の数
TOPIC_DAYS = 7              # ふだんの答えに 1 文添える話題: 対象の夜からこの日数以内
MOON_NIGHTS_AROUND = 1      # 「月の観察に向く夜」は、満月を見る夜の前後この夜数まで(仮の値)
TOPIC_MIN_ALT_DEG = 10.0    # 接近の 1 文は、いちばん近い時刻の高度がこれ以上のときだけ(仮の値。低い空は山や建物に隠れやすい)
BRIGHT_MOON = 0.5           # 流星群の 1 文で「月が明るい」と添える輝面比(仮の値)
FUJI_BACK_DAYS = 20         # 始まっている期間の始まりを知るために、さかのぼって見る日数
FUJI_STEP_DAYS = 60         # 14 夜の中に無いとき、次の 1 件を探す 1 回の日数


def _best_conjunctions(calendar: dict) -> list[dict]:
    """月との接近を、同じ相手が続く夜では、いちばん近い夜の 1 件だけにする(日付順)。"""
    out: list[dict] = []
    for d in sorted(calendar):
        for c in (calendar[d] or {}).get("moon_conjunctions", []):
            row = dict(c, night_date=d, last_night=d)
            prev = next((x for x in reversed(out) if x["id"] == c["id"] and (d - x["last_night"]).days == 1), None)
            if prev is None:
                out.append(row)
            elif c["separation_deg"] < prev["separation_deg"]:
                out[out.index(prev)] = row
            else:
                prev["last_night"] = d
    return sorted(out, key=lambda x: (x["night_date"], x["closest_time"]))


def fuji_periods(ts, eph, first: date, last: date, now: datetime, spots: list[dict] | None = None, find_next: bool = True) -> tuple[list[dict], dict | None]:
    """(first〜last の夜に重なる期間, 無いときだけ、いちばん近い次の 1 件)。今より前に終わった期間は出さない。
    期間の best_ahead は、これからの日のうち、いちばん重なりの深い日(中心の日が過ぎていれば best と違う)。"""
    spots = fa.load_viewpoints() if spots is None else spots

    def ahead(p: dict) -> dict | None:
        days = [r for r in p["days"] if r["time"] >= now]
        return dict(p, best_ahead=min(days, key=lambda r: r["separation_deg"] / r["radius_deg"])) if days else None

    end = last + timedelta(days=1)      # 最後の夜の明け方まで
    begin = datetime(first.year, first.month, first.day, 12, tzinfo=JST)
    noon = datetime(end.year, end.month, end.day, 12, tzinfo=JST)
    found, later = [], []
    for s in spots:
        # 終わりの前後で期間が切れないように、少し先まで見る
        for p in filter(None, map(ahead, fa.spot_periods(ts, eph, s, first - timedelta(days=FUJI_BACK_DAYS), end + timedelta(days=FUJI_BACK_DAYS)))):
            (found if any(begin <= r["time"] < noon and r["time"] >= now for r in p["days"]) else later).append(p)
    key = lambda p: (p["best_ahead"]["time"], p["body"])  # noqa: E731
    if found or not find_next:
        return sorted(found, key=key), None
    d = end + timedelta(days=FUJI_BACK_DAYS + 1)
    while not later and (d - first).days <= fa.NEXT_DAYS:
        stop = d + timedelta(days=FUJI_STEP_DAYS - 1)
        for s in spots:
            later += filter(None, map(ahead, fa.spot_periods(ts, eph, s, d, stop)))
        d = stop + timedelta(days=1)
    return [], min((p for p in later if p["best_ahead"]["time"] >= noon), key=key, default=None)


def shown_full_moons(ts, eph, lat: float, lon: float, first: date, last: date) -> list[dict]:
    """first〜last の夜に出す満月。shown_night は行に書く夜で、ふつうは見る夜(view_night)と同じ。
    瞬間が first の昼で、見る夜が昨夜だったものは、first の夜の行にする(月の出も first の夜の値)。"""
    out = []
    for m in mn.full_moons(ts, eph, lat, lon, first - timedelta(days=1), last):
        if m["view_night"] >= first:
            out.append(dict(m, shown_night=m["view_night"]))
        elif m["time"].date() == first and m["in_daytime"]:
            out.append(dict(m, shown_night=first, rise=sh.moon_events(ts, eph, lat, lon, first, first)[first]["rise"]))
    return out


def build(ex, ts, eph, lat: float, lon: float, nights: list[tuple], now: datetime, showers: list[dict] | None = None,
          spots: list[dict] | None = None, calendar: dict | None = None, find_next: bool = True) -> dict:
    """「天体ショー」の値。nights は (夜の日付, dark_start, dark_end) の並び(日付順)。showers は upcoming_showers の値。"""
    if not nights:
        return {}
    first, last = nights[0][0], nights[-1][0]
    if showers is None:
        showers = sh.upcoming_showers(ex, ts, eph, lat, lon, now)
    if calendar is None:
        calendar = sh.night_calendar(ex, ts, eph, lat, lon, nights, showers)
    phases = [{"name": g["moon"]["phase_event"]["name"], "time": g["moon"]["phase_event"]["time"], "night_date": d, "set": g["moon"]["set"], "rise": g["moon"]["rise"]}
              for d, g in sorted(calendar.items()) if g and g["moon"]["phase_event"] and g["moon"]["phase_event"]["name"] != "満月"]
    around = timedelta(days=MOON_NIGHTS_AROUND)
    full = mn.full_moons(ts, eph, lat, lon, first - around, last + around)      # 前後の夜は「月の観察に向く夜」に使う
    moon_nights = [n for n in (first + timedelta(days=i) for i in range((last - first).days + 1)) if any(abs(n - m["view_night"]) <= around for m in full)]
    fuji, fuji_next = fuji_periods(ts, eph, first, last, now, spots, find_next)
    return {"first": first, "last": last, "showers": sorted(showers, key=lambda s: s["peak_time"]), "conjunctions": _best_conjunctions(calendar),
            "phases": phases, "full_moons": shown_full_moons(ts, eph, lat, lon, first, last),
            "moon_nights": moon_nights, "traditional": mn.traditional_moons(first, last), "fuji": fuji, "fuji_next": fuji_next, "year": now.year}


# ---------- ふだんの答えに添える 1 文 ----------

def md(d: date) -> str:
    return f"{d.month}月{d.day}日"


def _clock(dt: datetime) -> str:
    """「午前2時ごろ」「午後11時半ごろ」(30 分単位)。"""
    t = sh.display_time(dt)
    return f"{'午前' if t.hour < 12 else '午後'}{t.hour % 12}時{'半' if t.minute else ''}"


def _shower_topic(s: dict) -> str | None:
    if s["radiant_start"] is None or sh.display_time(s["radiant_start"]) >= sh.display_time(s["radiant_end"]):
        return None
    a, b = sh.display_time(s["radiant_start"]), sh.display_time(s["radiant_end"])
    head = f"{md(s['night_date'])}の夜は、{s['name']}がいちばん多く見られるころで、見やすいのは"
    span = (f"{'次の日の' if a.date() > s['night_date'] else ''}{_clock(a)}ごろから"
            f"{'次の日の' if b.date() > s['night_date'] and a.date() == s['night_date'] else ''}{_clock(b)}ごろです")
    bright = s["moon_up_intervals"] and (s["moon_illuminated_fraction"] or 0) >= BRIGHT_MOON
    return head + span + ("(月が明るいので、見える数は少なめの見込みです)。" if bright else "。")


def _full_moon_topic(m: dict, night: date) -> str:
    d = max(m["shown_night"], night)
    note = mn.color_note(m["names"])
    return (f"{md(d)}の夜は、{m['names'][0]}と呼ばれる満月のころです。月は明るいので、星よりも月を楽しむ夜です"
            + (f"({note})。" if note else "。"))


def fuji_topic(p: dict, night: date) -> str:
    r = p["best_ahead"]
    what = ("朝日" if r["motion"] == "昇る" else "夕日") if p["body"] == "sun" else "満月に近い月"
    if p["first"] == p["last"]:
        when = f"{md(p['first'])}の{_clock(r['time'])}ごろ"
    else:
        when = f"{md(p['last'])}まで" if p["first"] < night else f"{md(p['first'])}から{md(p['last'])}まで"
    unconfirmed = f"、{fa.UNCONFIRMED}" if p["spot"].get("coordinate_status") == "unconfirmed" else ""
    return f"{when}は、{p['spot']['name']}から、{what}が富士山の頂上に重なる「{p['name']}」が見られる見込みです(計算の目安{unconfirmed})。"


def _conjunction_topic(c: dict) -> str:
    return f"{md(c['night_date'])}の夜は、月と{c['name']}が近くに並んで見えます。"


def topic(show: dict, night: date) -> str | None:
    """対象の夜から TOPIC_DAYS 日以内の話題を 1 つだけ。選ぶ順は、流星群の極大の夜 → 満月 → 富士山 → 月と惑星の接近。無ければ None。"""
    if not show:
        return None
    end = night + timedelta(days=TOPIC_DAYS)
    for s in show["showers"]:
        if s["night_date"] is not None and night <= s["night_date"] <= end:
            text = _shower_topic(s)
            if text:
                return text
    for m in show["full_moons"]:
        # 満月の瞬間が昼で、見る夜が前の晩になったときは、次の晩も「満月のころ」と言う
        if night <= m["shown_night"] <= end or (m["in_daytime"] and m["view_night"] + timedelta(days=1) == night):
            return _full_moon_topic(m, night)
    for p in show["fuji"]:
        if p["first"] <= end and p["last"] >= night:
            return fuji_topic(p, night)
    for c in show["conjunctions"]:
        if c["kind"] == "惑星" and c["alt_deg"] >= TOPIC_MIN_ALT_DEG and night <= c["night_date"] <= end:
            return _conjunction_topic(c)
    return None
