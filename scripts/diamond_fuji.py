"""【試作】太陽(ダイヤモンド富士)・月(パール富士)が、地点から見た富士山の山頂(剣ヶ峰)に重なる日時を探す(2026-12-17)。

    py -X utf8 scripts/diamond_fuji.py --spot 高尾山 --spot 田貫湖 --from 2026-12-17 --to 2027-03-31 [--out result.md]

- 通信しない。今ある天文計算(skyfield + de421.bsp)と、地点の一覧(stargazing_spots.json)の座標・標高だけを使う。
- 山頂の方位は楕円体の上の方位、見かけの高さは標高差・距離・地球の丸みから計算する。
- **大気差は入れていない**(太陽・月にも、山頂の見かけの高さにも)。低い空では太陽が実際より 0.1〜0.3 度ほど高く見えるので、
  時刻は数分、日付は 1 日ほどずれることがある。
- 山頂は 1 つの点として扱う(火口の縁の幅は見ない)。手前の山・建物・木・雲も見ない。
- 計算の結果は、実際の観測や公表された日付と照らしていない(未確認)。探索・レポート・候補の順位には使わない。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "step2_terrain"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

JST = timezone(timedelta(hours=9))
EARTH_RADIUS_M = 6371000.0
# 富士山の山頂(剣ヶ峰)。一般に知られている値の手入力で、この試作では一次資料と照らしていない(仮の値)
SUMMIT = {"name": "富士山 剣ヶ峰", "lat": 35.3606, "lon": 138.7274, "elevation_m": 3776.0}
BODIES = {"sun": ("太陽(ダイヤモンド富士)", 696000.0), "moon": ("月(パール富士)", 1737.4)}   # 半径 km(見かけの大きさの計算に使う)
STEP_SEC = 60          # 1 日を粗く見る刻み(仮の値)
FINE_SEC = 2           # 最も近い時刻の前後を細かく見る刻み(仮の値)


def summit_direction(lat: float, lon: float, elevation_m: float, summit: dict = SUMMIT) -> dict:
    """地点から見た山頂の方位・見かけの高さ(度)と距離(m)。大気差は入れない。"""
    from skyfield.api import wgs84
    a, b = math.radians(lat), math.radians(summit["lat"])
    # 楕円体の上の 2 点の差を地点の東・北・上の向きに直す(標高 0 どうし)。距離は球の半径での弧の長さに直す
    p, q = wgs84.latlon(lat, lon).itrs_xyz.m, wgs84.latlon(summit["lat"], summit["lon"]).itrs_xyz.m
    d = [y - x for x, y in zip(p, q)]
    l0 = math.radians(lon)
    east = -math.sin(l0) * d[0] + math.cos(l0) * d[1]
    north = -math.sin(a) * math.cos(l0) * d[0] - math.sin(a) * math.sin(l0) * d[1] + math.cos(a) * d[2]
    chord = math.sqrt(sum(x * x for x in d))
    dist = 2 * EARTH_RADIUS_M * math.asin(chord / (2 * EARTH_RADIUS_M))
    # 地球の丸み: 中心角 c だけ離れた、高さの違う 2 点の見上げる角度
    c, r1, r2 = dist / EARTH_RADIUS_M, EARTH_RADIUS_M + elevation_m, EARTH_RADIUS_M + summit["elevation_m"]
    alt = math.degrees(math.atan2(r2 * math.cos(c) - r1, r2 * math.sin(c)))
    return {"az_deg": math.degrees(math.atan2(east, north)) % 360.0, "alt_deg": alt, "distance_m": dist}


def _separation(az1, alt1, az2: float, alt2: float):
    """2 方向の離れ(度)。"""
    import numpy as np
    a, b, d = np.radians(alt1), math.radians(alt2), np.radians(np.asarray(az1) - az2)
    h = np.sin((a - b) / 2) ** 2 + np.cos(a) * math.cos(b) * np.sin(d / 2) ** 2
    return np.degrees(2 * np.arcsin(np.sqrt(h)))


def find_overlaps(ts, eph, lat: float, lon: float, elevation_m: float, first: date, last: date, body: str, summit: dict = SUMMIT) -> list[dict]:
    """first〜last(JST の日付)の日ごとに、太陽か月の中心が山頂の点にいちばん近づく時刻を求め、山頂の点が見かけの円の中に入る日だけを返す。"""
    import numpy as np
    from skyfield.api import wgs84
    target = summit_direction(lat, lon, elevation_m, summit)
    observer = eph["earth"] + wgs84.latlon(lat, lon, elevation_m=elevation_m)
    radius_km = BODIES[body][1]

    def look(start: datetime, step: int, count: int):
        s = start.astimezone(timezone.utc)
        t = ts.utc(s.year, s.month, s.day, s.hour, s.minute, s.second + np.arange(count) * step)
        pos = observer.at(t).observe(eph[body]).apparent()
        alt, az, dist = pos.altaz()
        return _separation(az.degrees, alt.degrees, target["az_deg"], target["alt_deg"]), az.degrees, alt.degrees, dist.km

    out, d = [], first
    while d <= last:
        day = datetime(d.year, d.month, d.day, tzinfo=JST)
        sep = look(day, STEP_SEC, 86400 // STEP_SEC)[0]
        rough = day + timedelta(seconds=int(np.argmin(sep)) * STEP_SEC)
        d += timedelta(days=1)
        if sep.min() > 1.0:      # 見かけの半径(約 0.27 度)よりずっと遠い日は、細かく見ない
            continue
        fine = rough - timedelta(seconds=STEP_SEC)
        sep, az, alt, km = look(fine, FINE_SEC, 2 * STEP_SEC // FINE_SEC + 1)
        k = int(np.argmin(sep))
        radius = math.degrees(math.asin(radius_km / km[k]))
        when = fine + timedelta(seconds=k * FINE_SEC)
        if sep[k] > radius or not (day <= when < day + timedelta(days=1)):
            continue
        t = ts.from_datetime(when)
        at = observer.at(t)
        sun = at.observe(eph["sun"]).apparent()
        row = {"body": body, "time": when, "separation_deg": float(sep[k]), "radius_deg": radius, "az_deg": float(az[k]), "alt_deg": float(alt[k]),
               "motion": "沈む" if 180 <= target["az_deg"] < 360 else "昇る", "sun_alt_deg": float(sun.altaz()[0].degrees), "illuminated_fraction": None}
        if body == "moon":
            row["illuminated_fraction"] = float(at.observe(eph["moon"]).apparent().fraction_illuminated(eph["sun"]))
        out.append(row)
    return out


def load_spot(name: str) -> dict:
    spots = [s for s in json.loads((ROOT / "stargazing_spots.json").read_text(encoding="utf-8"))["spots"] if s["name"] == name]
    if len(spots) != 1:
        raise SystemExit(f"地点の一覧に「{name}」が {len(spots)} 件あります(1 件に決まる名前で指定してください)")
    return spots[0]


def light_word(sun_alt: float) -> str:
    return "昼" if sun_alt > 0 else "薄明" if sun_alt > -18 else "夜"


def render(results: list[tuple[dict, dict, list[dict], list[dict]]], first: date, last: date) -> str:
    L = [f"期間: {first}〜{last}。山頂: {SUMMIT['name']}(緯度 {SUMMIT['lat']}・経度 {SUMMIT['lon']}・{SUMMIT['elevation_m']:.0f} m)。", ""]
    for spot, look, suns, moons in results:
        L += [f"### {spot['name']}(標高 {spot['elevation_m']:.0f} m)", "",
              f"山頂の方向: 方位 {look['az_deg']:.1f} 度・見かけの高さ {look['alt_deg']:.2f} 度・距離 {look['distance_m'] / 1000:.1f} km", "",
              "| 対象 | 日時(JST) | 中心と山頂の離れ | 向き | 月の輝面比 | 空の明るさ |", "|---|---|---|---|---|---|"]
        for r in suns + moons:
            lit = "—" if r["illuminated_fraction"] is None else f"{r['illuminated_fraction']:.2f}"
            L.append(f"| {BODIES[r['body']][0]} | {r['time']:%Y-%m-%d %H:%M} | {r['separation_deg']:.2f} 度 | {r['motion']} | {lit} | "
                     f"{'—' if r['body'] == 'sun' else light_word(r['sun_alt_deg'])} |")
        if not suns + moons:
            L.append("| (この期間には無い) | | | | | |")
        L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="【試作】太陽・月が富士山の山頂に重なる日時を探す(通信しない。大気差なし・未確認)")
    p.add_argument("--spot", action="append", required=True, help="地点の一覧の名前(何回でも)")
    p.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    p.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)
    from skyfield.api import load
    ts, eph = load.timescale(), load(str(ROOT / "step1_astronomy" / "de421.bsp"))
    results = []
    for name in a.spot:
        s = load_spot(name)
        args = (s["lat"], s["lon"], s["elevation_m"])
        results.append((s, summit_direction(*args), find_overlaps(ts, eph, *args, a.first, a.last, "sun"),
                        find_overlaps(ts, eph, *args, a.first, a.last, "moon")))
    text = render(results, a.first, a.last)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
