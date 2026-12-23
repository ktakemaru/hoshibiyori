"""太陽(ダイヤモンド富士)・月(パール富士)が、地点から見た富士山の山頂(剣ヶ峰)に重なる日時を探す(試作 2026-12-17、計算の直し 2026-12-24)。

    py -X utf8 scripts/diamond_fuji.py --spot "高尾山 山頂" --spot 田貫湖 --from 2026-12-17 --to 2027-03-31 [--out result.md]

    py -X utf8 scripts/diamond_fuji.py --next [--spot 田貫湖] [--body sun|moon|both] [--json-out out/fuji.json]   # 次はいつ、どこで

- --next は、今日から 400 日先までで、場所ごとに次の時期を出す(--spot を付けなければ、見る場所の表の全部)。続く日は 1 つの期間にまとめる。
  パール富士は、輝面比 0.90 以上・太陽の高度 3 度未満のものだけ(仮の境)。
- 通信しない。計算は fuji_alignment.py(大気差を入れた。決まりと限りはそこに書いてある)。
- --spot は、見る場所の表(fuji_viewpoints.json)の名前か id。無ければ、星空の地点の一覧(stargazing_spots.json)の名前で探す。
- 山頂は 1 つの点として扱う。手前の山・建物・木・雲は見ない。探索・候補の順位には使わない。
- ダイヤモンド富士は 3 か所で公表された目安と照らした。パール富士は未照合。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

import fuji_alignment as fa  # noqa: E402
from fuji_alignment import SUMMIT, find_overlaps, summit_direction  # noqa: E402

BODIES = {"sun": "太陽(ダイヤモンド富士)", "moon": "月(パール富士)"}


def open_ephemeris():
    """暦を開く(無いときに自動ダウンロードしない)。"""
    from hb_paths import DATA_ROOT, ephemeris_load
    path = DATA_ROOT / "step1_astronomy" / "de421.bsp"
    if not path.exists():
        raise SystemExit("天文暦 step1_astronomy/de421.bsp がありません(自動ダウンロード=通信はしません。先に用意してください)")
    return ephemeris_load.timescale(), ephemeris_load(str(path))


def load_spot(name: str) -> dict:
    spots = [s for s in fa.load_viewpoints() if name in (s["id"], s["name"])]
    spots = spots or [s for s in json.loads((ROOT / "stargazing_spots.json").read_text(encoding="utf-8"))["spots"] if s["name"] == name]
    if len(spots) != 1:
        raise SystemExit(f"「{name}」が {len(spots)} 件あります(見る場所の表か地点の一覧の、1 件に決まる名前で指定してください)")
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
            L.append(f"| {BODIES[r['body']]} | {r['time']:%Y-%m-%d %H:%M} | {r['separation_deg']:.2f} 度 | {r['motion']} | {lit} | "
                     f"{'—' if r['body'] == 'sun' else light_word(r['sun_alt_deg'])} |")
        if not suns + moons:
            L.append("| (この期間には無い) | | | | | |")
        L.append("")
    return "\n".join(L)


BODY_CHOICES = {"sun": ("sun",), "moon": ("moon",), "both": ("sun", "moon")}


def next_periods(ts, eph, spots: list[dict], now: datetime, bodies=("sun", "moon"), days: int = fa.NEXT_DAYS) -> list[dict]:
    """場所ごとの、今日から days 日先までの次の時期(ダイヤモンド富士・パール富士それぞれ、いちばん早い 1 つ。無ければ None)。
    始まっている期間は、今日より前の日も含めた期間のまま出す。今日の時刻が過ぎた日だけの期間は出さない。"""
    today, out = now.date(), []
    for s in spots:
        found = fa.spot_periods(ts, eph, s, today - timedelta(days=20), today + timedelta(days=days), bodies)
        rec = {"spot": s, "direction": summit_direction(s["lat"], s["lon"], s["elevation_m"])}
        for b in bodies:
            rec[b] = next((p for p in found if p["body"] == b and p["days"][-1]["time"] >= now), None)
        out.append(rec)
    return out


def _span(p: dict) -> str:
    return f"{p['first']}" if p["first"] == p["last"] else f"{p['first']}〜{p['last']}"


def render_next(results: list[dict], now: datetime, bodies) -> str:
    L = [f"今日({now.date()})から {fa.NEXT_DAYS} 日先までの、次の時期", ""]
    for r in results:
        s = r["spot"]
        mark = f"({fa.UNCONFIRMED})" if s.get("coordinate_status") == "unconfirmed" else ""
        L.append(f"■ {s['name']}{mark}")
        for b in bodies:
            p = r[b]
            if p is None:
                L.append(f"- {fa.NAMES[b]}: この期間には無い")
                continue
            c = p["best"]
            lit = "" if c["illuminated_fraction"] is None else f"・月の輝面比 {c['illuminated_fraction']:.2f}"
            L.append(f"- {p['name']}: {_span(p)}(中心の日 {c['time']:%Y-%m-%d %H:%M}・{c['motion']}・方位 {c['az_deg']:.0f} 度・高度 {c['alt_deg']:.1f} 度{lit})")
        if s.get("note"):
            L.append(f"  {s['note']}")
        L.append("")
    return "\n".join(L + [f"※ {n}" for n in fa.NOTES] + ([f"※ {fa.PEARL_NOTE}"] if "moon" in bodies else []))


def next_record(results: list[dict], now: datetime, bodies) -> dict:
    def day(r):
        return {**{k: v for k, v in r.items() if k != "time"}, "time": r["time"].isoformat(timespec="seconds")}

    def period(p):
        return None if p is None else {"name": p["name"], "first": p["first"].isoformat(), "last": p["last"].isoformat(),
                                       "center": day(p["best"]), "days": [day(r) for r in p["days"]]}
    return {"schema": "hoshibiyori-fuji-next/1", "computed_at": now.isoformat(timespec="seconds"), "days_ahead": fa.NEXT_DAYS,
            "pearl_limits": {"min_illuminated_fraction": fa.PEARL_MIN_FRACTION, "max_sun_alt_deg": fa.PEARL_MAX_SUN_ALT_DEG},
            "notes": [*fa.NOTES, *([fa.PEARL_NOTE] if "moon" in bodies else [])],
            "spots": [{"spot": r["spot"], "summit_direction": r["direction"], **{b: period(r[b]) for b in bodies}} for r in results]}


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    p = argparse.ArgumentParser(description="太陽・月が富士山の山頂に重なる日時を探す(通信しない)")
    p.add_argument("--next", action="store_true", help=f"今日から {fa.NEXT_DAYS} 日先までの、次の時期を場所ごとに出す")
    p.add_argument("--body", choices=tuple(BODY_CHOICES), default="both", help="太陽(ダイヤモンド富士)か月(パール富士)か両方(既定)")
    p.add_argument("--json-out", type=Path, default=None, help="--next と同じ内容を JSON で書く")
    p.add_argument("--spot", action="append", default=None, help="見る場所の表の名前か id、または地点の一覧の名前(何回でも)")
    p.add_argument("--from", dest="first", type=date.fromisoformat, default=None)
    p.add_argument("--to", dest="last", type=date.fromisoformat, default=None)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)
    if a.next:
        if a.first or a.last:
            p.error("--next と --from・--to は一緒に使えません")
    elif not (a.spot and a.first and a.last):
        p.error("--next を付けるか、--spot・--from・--to を指定してください")
    elif a.json_out:
        p.error("--json-out は --next と一緒に使います")
    ts, eph = open_ephemeris()
    bodies = BODY_CHOICES[a.body]
    if a.next:
        now = now or datetime.now(fa.JST)
        spots = [load_spot(n) for n in a.spot] if a.spot else fa.load_viewpoints()
        got = next_periods(ts, eph, spots, now, bodies)
        text = render_next(got, now, bodies)
        if a.json_out:
            a.json_out.parent.mkdir(parents=True, exist_ok=True)
            a.json_out.write_text(json.dumps(next_record(got, now, bodies), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if a.out:
            a.out.write_text(text, encoding="utf-8")
        print(text)
        return 0
    results = []
    for name in a.spot:
        s = load_spot(name)
        args = (s["lat"], s["lon"], s["elevation_m"])
        results.append((s, summit_direction(*args), *(find_overlaps(ts, eph, *args, a.first, a.last, b) if b in bodies else [] for b in ("sun", "moon"))))
    text = render(results, a.first, a.last)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
