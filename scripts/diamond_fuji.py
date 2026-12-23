"""太陽(ダイヤモンド富士)・月(パール富士)が、地点から見た富士山の山頂(剣ヶ峰)に重なる日時を探す(試作 2026-12-17、計算の直し 2026-12-24)。

    py -X utf8 scripts/diamond_fuji.py --spot "高尾山 山頂" --spot 田貫湖 --from 2026-12-17 --to 2027-03-31 [--out result.md]

- 通信しない。計算は fuji_alignment.py(大気差を入れた。決まりと限りはそこに書いてある)。
- --spot は、見る場所の表(fuji_viewpoints.json)の名前か id。無ければ、星空の地点の一覧(stargazing_spots.json)の名前で探す。
- 山頂は 1 つの点として扱う。手前の山・建物・木・雲は見ない。探索・候補の順位には使わない。
- ダイヤモンド富士は 3 か所で公表された目安と照らした。パール富士は未照合。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="太陽・月が富士山の山頂に重なる日時を探す(通信しない)")
    p.add_argument("--spot", action="append", required=True, help="見る場所の表の名前か id、または地点の一覧の名前(何回でも)")
    p.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    p.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    p.add_argument("--out", type=Path, default=None)
    a = p.parse_args(argv)
    ts, eph = open_ephemeris()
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
