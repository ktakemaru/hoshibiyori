"""「天体ショー」の枠(generate_report.render_sky_show)と、答えに添える 1 文(sky_show.topic)・scripts/sky_events.py・
scripts/diamond_fuji.py --next のテスト。通信しない。固定の日付だけを使う。"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (Path(__file__).resolve().parent, ROOT / "scripts"):
    sys.path.insert(0, str(p))

from test_json_highlights import BSP, JST, REF, night  # noqa: E402

import diamond_fuji as df  # noqa: E402
import explore_hoshibiyori as ex  # noqa: E402
import fuji_alignment as fa  # noqa: E402
import generate_report as gr  # noqa: E402
import sky_highlights as sh  # noqa: E402
import sky_show as ss  # noqa: E402


def at(*a):
    return datetime(*a, tzinfo=JST)


D = date(2027, 3, 1)
EMPTY = {"first": D, "last": D + timedelta(days=13), "showers": [], "conjunctions": [], "phases": [], "full_moons": [], "moon_nights": [],
         "traditional": [], "fuji": [], "fuji_next": None, "year": 2027}


def shower(d=date(2027, 3, 4), radiant=True, moon=0.1):
    n = datetime(d.year, d.month, d.day, tzinfo=JST)
    return {"id": "x", "name": "ある<流星群", "peak_time": n + timedelta(hours=26), "zhr": 50, "japan_hourly_text": "5", "caveat": sh.METEOR_CAVEAT, "source": "x", "night_date": d,
            "radiant_start": n + timedelta(hours=23) if radiant else None, "radiant_end": n + timedelta(hours=28, minutes=30) if radiant else None,
            "moon_up_intervals": [{"start": n + timedelta(hours=20), "end": n + timedelta(hours=28)}], "moon_illuminated_fraction": moon}


def full_moon(d=date(2027, 3, 5), names=("ワームムーン",)):
    return {"time": at(d.year, d.month, d.day, 21, 0), "year": 2027, "names": list(names), "distance_km": 380000.0, "supermoon": False,
            "closest_of_year": False, "farthest_of_year": False, "view_night": d, "shown_night": d, "in_daytime": False,
            "rise": {"time": at(d.year, d.month, d.day, 17, 30), "az_deg": 90.0}}


def conjunction(d=date(2027, 3, 2), id_="jupiter", name="木星", kind="惑星", sep=2.0, alt=40.0):
    return {"id": id_, "name": name, "kind": kind, "closest_time": at(d.year, d.month, d.day, 20, 0), "separation_deg": sep, "az_deg": 180.0,
            "alt_deg": alt, "coordinates_unverified": False, "night_date": d}


def fuji(first=date(2027, 3, 3), last=date(2027, 3, 4)):
    r = {"body": "sun", "time": at(first.year, first.month, first.day, 16, 40), "separation_deg": 0.1, "radius_deg": 0.27, "az_deg": 250.0, "alt_deg": 8.0,
         "motion": "沈む", "sun_alt_deg": 8.0, "illuminated_fraction": None}
    return {"body": "sun", "name": "ダイヤモンド富士", "first": first, "last": last, "best": r, "best_ahead": r, "days": [r],
            "spot": {"name": "ある山", "coordinate_status": "unconfirmed", "direction": "夕", "note": None}}


class FrameTests(unittest.TestCase):
    def test_nothing(self):
        self.assertEqual(gr.render_sky_show(None), "")
        self.assertEqual(gr.render_sky_show(EMPTY), "")

    def test_kinds_without_rows_have_no_heading(self):
        page = gr.render_sky_show(dict(EMPTY, conjunctions=[conjunction()]))
        self.assertIn("<h4 class=\"guide-slot\">月と惑星・明るい星の接近</h4>", page)
        self.assertIn("<b>3月2日の夜、月と木星が近づきます</b>: いちばん近いのは20:00ごろ、南の高度40°(月との間は2.0°)", page)
        for title in ("流星群</h4>", "月の満ち欠け", "ダイヤモンド富士"):
            self.assertNotIn(title, page)

    def test_escape_and_no_external_parts(self):
        page = gr.render_sky_show(dict(EMPTY, showers=[shower()]))
        self.assertIn("ある&lt;流星群", page)
        self.assertNotIn("ある<流星群", page)
        self.assertNotRegex(page, r"<(script|img|link)|https?://")
        self.assertIn(sh.METEOR_SURGE_NOTE, page)

    def test_showers_are_not_in_two_places(self):
        guide = {"night_date": D, "min_alt_deg": 15.0, "slots": [], "not_visible": [{"name": "ある星", "next_month": None}], "showers": [shower()], "winter_band": None}
        with_show = gr.render_tier1([], {}, "", guide, None, dict(EMPTY, showers=[shower()]))
        self.assertEqual(with_show.count("見える数の目安"), 1)
        self.assertLess(with_show.index("この時期の見どころ"), with_show.index("天体ショー"))
        self.assertEqual(gr.render_tier1([], {}, "", guide, None).count("見える数の目安"), 1)       # 枠が無ければ今までの場所

    def test_unconfirmed_place_and_notes(self):
        page = gr.render_sky_show(dict(EMPTY, fuji=[fuji()]))
        self.assertIn("3月3日〜3月4日、ある山(位置は確認中)でダイヤモンド富士", page)
        for n in fa.NOTES:
            self.assertIn(n, page)
        self.assertIn("次は3月3日〜3月4日、ある山", gr.render_sky_show(dict(EMPTY, fuji_next=fuji())))

    def test_colour_note(self):
        page = gr.render_sky_show(dict(EMPTY, full_moons=[full_moon(names=("ストロベリームーン",))]))
        self.assertIn("月がその色に見えるという意味ではありません", page)


class ConjunctionTests(unittest.TestCase):
    def test_only_the_closest_of_consecutive_nights(self):
        cal = {D + timedelta(days=i): {"moon_conjunctions": [conjunction(D + timedelta(days=i), sep=s)]} for i, s in enumerate((4.0, 1.5, 3.0))}
        cal[D + timedelta(days=9)] = {"moon_conjunctions": [conjunction(D + timedelta(days=9), sep=4.5)]}
        cal[D + timedelta(days=4)] = None
        self.assertEqual([(c["night_date"], c["separation_deg"]) for c in ss._best_conjunctions(cal)], [(D + timedelta(days=1), 1.5), (D + timedelta(days=9), 4.5)])


class TopicTests(unittest.TestCase):
    ALL = dict(EMPTY, showers=[shower()], full_moons=[full_moon()], fuji=[fuji()], conjunctions=[conjunction()])

    def test_order(self):
        s = dict(self.ALL)
        for key, word in (("showers", "流星群"), ("full_moons", "ワームムーン"), ("fuji", "ダイヤモンド富士"), ("conjunctions", "月と木星")):
            self.assertIn(word, ss.topic(s, D))
            s[key] = []
        self.assertIsNone(ss.topic(s, D))
        self.assertIsNone(ss.topic({}, D))

    def test_seven_days(self):
        s = dict(EMPTY, showers=[shower(D + timedelta(days=7))])
        self.assertIsNotNone(ss.topic(s, D))
        self.assertIsNone(ss.topic(s, D - timedelta(days=1)))
        self.assertIsNone(ss.topic(s, D + timedelta(days=8)))

    def test_plain_words(self):
        for key in ("showers", "full_moons", "fuji", "conjunctions"):
            text = ss.topic(dict(EMPTY, **{key: self.ALL[key]}), D)
            for w in ("放射点", "輝面比", "離角"):
                self.assertNotIn(w, text)
        self.assertEqual(ss.topic(dict(EMPTY, showers=[shower()]), D),
                         "3月4日の夜は、ある<流星群がいちばん多く見られるころで、見やすいのは午後11時ごろから次の日の午前4時半ごろです。")
        self.assertIn("月が明るいので", ss.topic(dict(EMPTY, showers=[shower(moon=0.9)]), D))
        self.assertEqual(ss.topic(dict(EMPTY, fuji=[fuji()]), D),
                         "3月3日から3月4日までは、ある山から、夕日が富士山の頂上に重なる「ダイヤモンド富士」が見られる見込みです(計算の目安、位置は確認中)。")
        self.assertTrue(ss.topic(dict(EMPTY, fuji=[fuji()]), date(2027, 3, 4)).startswith("3月4日までは、ある山から、夕日が"))
        self.assertTrue(ss.topic(dict(EMPTY, fuji=[fuji(last=date(2027, 3, 3))]), D).startswith("3月3日の午後4時半ごろは、"))

    def test_skips_what_cannot_be_seen(self):
        self.assertIn("ワームムーン", ss.topic(dict(self.ALL, showers=[shower(radiant=False)]), D))
        self.assertIsNone(ss.topic(dict(EMPTY, conjunctions=[conjunction(alt=2.0)]), D))
        self.assertIsNone(ss.topic(dict(EMPTY, conjunctions=[conjunction(id_="spica", name="スピカ", kind="星")]), D))


@unittest.skipUnless(BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class CalculatedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ts, cls.eph = ex.load.timescale(), ex.load(str(BSP))

    def show(self, now, nights=14):
        ns = [night(self.ts, self.eph, now.date() + timedelta(days=i)) for i in range(nights)]
        return ss.build(ex, self.ts, self.eph, REF["lat"], REF["lon"], [(n.night_date, n.dark_start, n.dark_end) for n in ns], now)

    def test_full_moon_of_today_and_the_running_period(self):
        """2026-12-24 の昼に満月。見る夜は前の晩だが、今夜の行・今夜の 1 文として出る。高尾山は期間の途中(12/16〜27)。"""
        s = self.show(at(2026, 12, 24, 15))
        self.assertEqual([(m["view_night"], m["shown_night"], m["rise"]["time"].date()) for m in s["full_moons"]],
                         [(date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 24))])
        self.assertEqual(s["moon_nights"], [date(2026, 12, 24)])
        self.assertEqual([(p["spot"]["id"], p["first"], p["last"], p["best"]["time"].date(), p["best_ahead"]["time"].date()) for p in s["fuji"]],
                         [("takao-summit", date(2026, 12, 16), date(2026, 12, 27), date(2026, 12, 22), date(2026, 12, 24))])
        self.assertIsNone(s["fuji_next"])
        page = gr.render_sky_show(s)
        self.assertIn("12月24日の夜、満月(コールドムーン・スーパームーン・今年いちばん近い満月)", page)
        self.assertIn("満月の瞬間は12月24日 10:28(昼)", page)
        self.assertIn("1月3日の夜、しぶんぎ座流星群", page)
        self.assertIn("12月27日の夜、月と木星が近づきます", page)
        self.assertIn("12月24日は、月の観察に向く夜です", page)
        self.assertEqual(ss.topic(s, date(2026, 12, 24)), "12月24日の夜は、コールドムーンと呼ばれる満月のころです。月は明るいので、星よりも月を楽しむ夜です。")

    def test_full_moon_night_and_the_next_fuji(self):
        s = self.show(at(2027, 1, 21, 15), 3)
        self.assertEqual([m["shown_night"] for m in s["full_moons"]], [date(2027, 1, 22)])
        self.assertEqual(s["moon_nights"], [date(2027, 1, d) for d in (21, 22, 23)])
        self.assertEqual(s["fuji"], [])
        self.assertEqual((s["fuji_next"]["spot"]["id"], s["fuji_next"]["first"]), ("yamanakako-panoramadai", date(2027, 2, 22)))

    def test_next_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, out = Path(tmp) / "x.json", io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(df.main(["--next", "--body", "sun", "--spot", "takao-summit", "--spot", "田貫湖", "--json-out", str(path)],
                                         now=at(2026, 12, 24, 9)), 0)
            doc = json.loads(path.read_text(encoding="utf-8"))
        text = out.getvalue()
        self.assertIn("■ 高尾山 山頂(位置は確認中)", text)
        self.assertIn("2026-12-16〜2026-12-27(中心の日 2026-12-22 16:12", text)
        self.assertIn("2027-04-22〜2027-04-23(中心の日 2027-04-23 06:06", text)
        self.assertNotIn("パール富士", text)
        for n in fa.NOTES:
            self.assertIn(n, text)
        self.assertEqual([(s["sun"]["first"], s["sun"]["last"], len(s["sun"]["days"])) for s in doc["spots"]],
                         [("2026-12-16", "2026-12-27", 12), ("2027-04-22", "2027-04-23", 2)])
        self.assertNotIn("moon", doc["spots"][0])

    def test_command(self):
        import sky_events as cmd
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cmd.main(["--next-moon"], now=at(2027, 6, 1, 12)), 0)
        self.assertIn("6月18日の夜、満月(ストロベリームーン)", out.getvalue())
        self.assertIn("その色に見えるという意味ではありません", out.getvalue())
        self.assertEqual(cmd.topic_line(None), "話題: なし")
        self.assertEqual((cmd.tonight(at(2026, 12, 24, 3)), cmd.tonight(at(2026, 12, 24, 15))), (date(2026, 12, 23), date(2026, 12, 24)))


if __name__ == "__main__":
    unittest.main()
