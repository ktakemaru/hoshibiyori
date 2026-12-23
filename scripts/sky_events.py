"""「天体ショーは?」「次の満月は何ムーン?」に答える値と、ふだんの答えに添える 1 文を出す(通信しない)。2026-12-24 追加。

    py -X utf8 scripts/sky_events.py --topic --night 2026-12-26   # 対象の夜から 7 日以内の話題を 1 文だけ。無ければ「話題: なし」
    py -X utf8 scripts/sky_events.py                              # 今夜から 14 夜の天体ショー(レポートの枠と同じ中身)
    py -X utf8 scripts/sky_events.py --next-moon                  # 次の満月の呼び名・見る夜

(名前を sky_show.py と分けているのは、scripts/ を先に読む道具で、リポジトリ直下の部品 sky_show.py とぶつからないようにするため)
値は sky_show.py・moon_names.py・fuji_alignment.py の計算だけ。基準の地点(石廊崎)・平らな地平線の目安で、地形・雲は見ない。
ダイヤモンド富士の次の時期は scripts/diamond_fuji.py --next。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import generate_report as gr  # noqa: E402  (step1〜5 の置き場所も、ここで読めるようになる)
import explore_hoshibiyori as ex  # noqa: E402
import moon_names as mn  # noqa: E402
import sky_show  # noqa: E402
from hb_paths import DATA_ROOT, ephemeris_load  # noqa: E402

JST = sky_show.JST
MORNING_HOUR = 6            # これより前は、前の日に始まった夜を「今夜」とする(仮の値)


def tonight(now: datetime) -> date:
    return now.date() - timedelta(days=1) if now.hour < MORNING_HOUR else now.date()


def topic_line(text: str | None) -> str:
    return f"話題: {text or 'なし'}"


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    p = argparse.ArgumentParser(description="天体ショー(流星群・接近・満月の呼び名・ダイヤモンド富士)の値と、答えに添える 1 文(通信しない)")
    p.add_argument("--night", type=date.fromisoformat, default=None, help="対象の夜の始まりの日付(既定は今夜)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--topic", action="store_true", help=f"対象の夜から {sky_show.TOPIC_DAYS} 日以内の話題を 1 文だけ")
    mode.add_argument("--next-moon", action="store_true", help="次の満月の呼び名・見る夜")
    a = p.parse_args(argv)
    now = now or datetime.now(JST)
    night = a.night or tonight(now)
    path = DATA_ROOT / "step1_astronomy" / "de421.bsp"
    if not path.exists():
        print("[エラー] 天文暦 step1_astronomy/de421.bsp がありません(自動ダウンロード=通信はしません。先に用意してください)", file=sys.stderr)
        return 1
    ts, eph = ephemeris_load.timescale(), ephemeris_load(str(path))
    ref = next(s for s in ex.load_candidate_sites() if s["name"] == "石廊崎")
    lat, lon = ref["lat"], ref["lon"]
    if a.next_moon:
        head, text = gr._show_full_moon(sky_show.shown_full_moons(ts, eph, lat, lon, night, night + timedelta(days=31))[0], now.year)
        print(f"{head}: {text}\n{mn.NAMES_NOTE}。{mn.SUPERMOON_NOTE}。")
        return 0
    days = sky_show.TOPIC_DAYS + 1 if a.topic else sky_show.SHOW_NIGHTS
    nights = [(d, *ex.find_astro_dark_events(ts, eph, lat, lon, datetime(d.year, d.month, d.day, tzinfo=JST)))
              for d in (night + timedelta(days=i) for i in range(days))]
    # 先の夜を聞かれたら、その日の昼から数える(過ぎた分を外す時刻)
    since = max(now, datetime(night.year, night.month, night.day, 12, tzinfo=JST)) if night > tonight(now) else now
    show = sky_show.build(ex, ts, eph, lat, lon, nights, since, find_next=not a.topic)
    if a.topic:
        print(topic_line(sky_show.topic(show, night)))
        return 0
    print(f"天体ショー({show['first']} の夜〜{show['last']} の夜。基準の地点・平らな地平線の計算で、地形・雲は見ていません)")
    for title, rows, note in gr.sky_show_blocks(show):
        print(f"\n[{title}]")
        for head, text in rows:
            print(f"- {head}" + (f": {text}" if text else ""))
        if note:
            print(f"  ({note})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
