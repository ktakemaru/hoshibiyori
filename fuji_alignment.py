"""太陽(ダイヤモンド富士)・月(パール富士)が、地点から見た富士山の山頂(剣ヶ峰)に重なる日時の計算。2026-12-24 追加
(試作 scripts/diamond_fuji.py の計算の部分を移し、大気差を入れた)。

- 通信しない。skyfield と de421.bsp、見る場所の表 fuji_viewpoints.json だけを使う。
- 大気差: 太陽・月は skyfield の altaz(temperature_C=5, pressure_mbar=P)、P = 1013.25 × exp(-標高m / 8400)。
  山頂の見かけの高さには 0.13 / 2 × 中心角(度) を足す。どちらも標準の値で、公表された日付に合わせ込んでいない。
- 判定は「山頂の点が、太陽・月の見かけの円の中に入る日」。山頂は 1 つの点(火口の縁の幅は見ない)。手前の山・建物・木・雲も見ない。
- 星空の地点選び・点数・順位には使わない。パール富士の計算は、公表された日付と照らしていない(未照合)。
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VIEWPOINTS_PATH = ROOT / "fuji_viewpoints.json"
JST = timezone(timedelta(hours=9))
EARTH_RADIUS_M = 6371000.0
# 富士山の山頂(剣ヶ峰)。一般に知られている値の手入力で、一次資料と照らしていない(仮の値)
SUMMIT = {"name": "富士山 剣ヶ峰", "lat": 35.3606, "lon": 138.7274, "elevation_m": 3776.0}
RADIUS_KM = {"sun": 696000.0, "moon": 1737.4}      # 見かけの大きさの計算に使う半径
NAMES = {"sun": "ダイヤモンド富士", "moon": "パール富士"}
TEMPERATURE_C = 5.0
TERRESTRIAL_K = 0.13        # 地上の見通しの屈折の係数(山頂の見かけの高さに使う)

COARSE_MIN = 30             # 粗く見る刻み(分)。刻みの間は、2 点を結ぶ線で近似する(30 分 = 約 7.5 度の弧で、線とのずれは 0.13 度まで)
COARSE_NEAR_DEG = 1.0       # その線がこれより近づかない日は、細かく見ない(見かけの半径 0.27 度 + 近似のずれより十分大きい)
FINE_HALF_MIN = 4           # 細かく見る幅(近似で最も近い時刻の前後。分)
FINE_SEC = 2                # 細かく見る刻み(秒)
CHUNK_DAYS = 50             # 1 回にまとめて計算する日数(メモリを抑える)

NEXT_DAYS = 400             # 「次はいつ」を探す日数
PEARL_MIN_FRACTION = 0.90   # パール富士として出す輝面比の下限(仮の値)
PEARL_MAX_SUN_ALT_DEG = 3.0 # パール富士として出す太陽の高度の上限(仮の値)

NOTES = (
    "計算による目安です。立つ位置が数百m違うと、見える日がずれます。",
    "山頂を1つの点として計算しています。富士山に近い場所では火口の幅があるため、実際に見える日は前後に広がります。",
    "手前の木・建物・雲は見ていません。日が近いときは、当日の富士山の方向の雲を確かめてください。",
)
PEARL_NOTE = "パール富士の計算は、公表された日付とまだ照らしていません(未照合)。"
UNCONFIRMED = "位置は確認中"


def pressure_mbar(elevation_m: float) -> float:
    return 1013.25 * math.exp(-elevation_m / 8400.0)


def summit_direction(lat: float, lon: float, elevation_m: float, summit: dict = SUMMIT) -> dict:
    """地点から見た山頂の方位・見かけの高さ(度)と距離(m)。alt_deg は大気差を入れた高さ、alt_geometric_deg は入れない高さ。"""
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
    return {"az_deg": math.degrees(math.atan2(east, north)) % 360.0, "alt_deg": alt + TERRESTRIAL_K / 2 * math.degrees(c),
            "alt_geometric_deg": alt, "distance_m": dist}


def separation(az1, alt1, az2: float, alt2: float):
    """2 方向の離れ(度)。"""
    import numpy as np
    a, b, d = np.radians(alt1), math.radians(alt2), np.radians(np.asarray(az1) - az2)
    h = np.sin((a - b) / 2) ** 2 + np.cos(a) * math.cos(b) * np.sin(d / 2) ** 2
    return np.degrees(2 * np.arcsin(np.sqrt(h)))


def _unit(az, alt):
    import numpy as np
    a, h = np.radians(az), np.radians(alt)
    return np.stack([np.cos(h) * np.sin(a), np.cos(h) * np.cos(a), np.sin(h)], axis=-1)


def _nearest_on_segments(points, target):
    """続く 2 点を結ぶ線ごとの、target にいちばん近い所。(離れ(度)、線の中の割合 0〜1)。"""
    import numpy as np
    a, step = points[:-1], points[1:] - points[:-1]
    f = np.clip(((target - a) * step).sum(axis=1) / (step * step).sum(axis=1), 0.0, 1.0)
    near = a + f[:, None] * step
    return np.degrees(np.linalg.norm(near / np.linalg.norm(near, axis=1)[:, None] - target, axis=1)), f


def find_overlaps(ts, eph, lat: float, lon: float, elevation_m: float, first: date, last: date, body: str, summit: dict = SUMMIT) -> list[dict]:
    """first〜last(JST の日付)の日ごとに、太陽か月の中心が山頂の点にいちばん近づく時刻を求め、山頂の点が見かけの円の中に入る日だけを返す。"""
    import numpy as np
    from skyfield.api import wgs84
    target = summit_direction(lat, lon, elevation_m, summit)
    observer = eph["earth"] + wgs84.latlon(lat, lon, elevation_m=elevation_m)
    pressure = pressure_mbar(elevation_m)

    def look(start: datetime, step_sec: int, count: int):
        s = start.astimezone(timezone.utc)
        t = ts.utc(s.year, s.month, s.day, s.hour, s.minute, s.second + np.arange(count) * step_sec)
        alt, az, dist = observer.at(t).observe(eph[body]).apparent().altaz(temperature_C=TEMPERATURE_C, pressure_mbar=pressure)
        return separation(az.degrees, alt.degrees, target["az_deg"], target["alt_deg"]), az.degrees, alt.degrees, dist.km

    per_day, out, d = 24 * 60 // COARSE_MIN, [], first
    while d <= last:
        days = min(CHUNK_DAYS, (last - d).days + 1)
        _, az, alt, _ = look(datetime(d.year, d.month, d.day, tzinfo=JST), COARSE_MIN * 60, days * per_day + 1)
        rough, part = _nearest_on_segments(_unit(az, alt), _unit(target["az_deg"], target["alt_deg"]))
        rough, part = rough.reshape(days, per_day), part.reshape(days, per_day)
        for i in np.flatnonzero(rough.min(axis=1) <= COARSE_NEAR_DEG):
            day = datetime(d.year, d.month, d.day, tzinfo=JST) + timedelta(days=int(i))
            j = int(np.argmin(rough[i]))
            begin = day + timedelta(minutes=round((j + float(part[i, j])) * COARSE_MIN) - FINE_HALF_MIN)
            sep, az, alt, km = look(begin, FINE_SEC, 2 * FINE_HALF_MIN * 60 // FINE_SEC + 1)
            k = int(np.argmin(sep))
            radius = math.degrees(math.asin(RADIUS_KM[body] / km[k]))
            when = begin + timedelta(seconds=k * FINE_SEC)
            if sep[k] > radius or not (day <= when < day + timedelta(days=1)):
                continue
            at = observer.at(ts.from_datetime(when))
            row = {"body": body, "time": when, "separation_deg": float(sep[k]), "radius_deg": radius, "az_deg": float(az[k]),
                   "alt_deg": float(alt[k]), "motion": "沈む" if 180 <= target["az_deg"] < 360 else "昇る",
                   "sun_alt_deg": float(at.observe(eph["sun"]).apparent().altaz()[0].degrees), "illuminated_fraction": None}
            if body == "moon":
                row["illuminated_fraction"] = float(at.observe(eph["moon"]).apparent().fraction_illuminated(eph["sun"]))
            out.append(row)
        d += timedelta(days=days)
    return out


def worth_showing(row: dict) -> bool:
    """太陽は全部。月は、輝面比と太陽の高度が仮の境の中のものだけ。"""
    return row["body"] == "sun" or (row["illuminated_fraction"] >= PEARL_MIN_FRACTION and row["sun_alt_deg"] < PEARL_MAX_SUN_ALT_DEG)


def periods(rows: list[dict]) -> list[dict]:
    """重なる日の並び(日付順)を、続く日ごとの期間にまとめる。best は中心の日(いちばん重なりの深い日)。"""
    groups: list[list[dict]] = []
    for r in rows:
        if groups and (r["time"].date() - groups[-1][-1]["time"].date()).days == 1:
            groups[-1].append(r)
        else:
            groups.append([r])
    return [{"body": g[0]["body"], "name": NAMES[g[0]["body"]], "first": g[0]["time"].date(), "last": g[-1]["time"].date(),
             "best": min(g, key=lambda r: r["separation_deg"] / r["radius_deg"]), "days": g} for g in groups]


def load_viewpoints(path: Path = VIEWPOINTS_PATH) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["viewpoints"]


def spot_periods(ts, eph, spot: dict, first: date, last: date, bodies=("sun", "moon")) -> list[dict]:
    """1 つの場所の、first〜last の期間(早い順)。各期間に場所(spot)を付ける。"""
    out = []
    for body in bodies:
        rows = find_overlaps(ts, eph, spot["lat"], spot["lon"], spot["elevation_m"], first, last, body)
        out += [dict(p, spot=spot) for p in periods([r for r in rows if worth_showing(r)])]
    return sorted(out, key=lambda p: (p["best"]["time"], p["body"]))
