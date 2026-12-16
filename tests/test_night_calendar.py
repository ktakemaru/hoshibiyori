"""夜空の暦(highlights.calendar。2026-12-16)の単体テスト(通信しない)。固定の日付(しぶんぎ座流星群の極大の夜 2027-01-03 と次の夜)で確かめる。
天文計算は step1_astronomy/de421.bsp が無い環境ではスキップする。"""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_json_highlights import BSP, JST, REF, SCHEMA, night  # noqa: E402

import explore_hoshibiyori as ex  # noqa: E402
import explore_json as ej  # noqa: E402
import sky_highlights as sh  # noqa: E402
from test_explore_json import validate  # noqa: E402

NOW = datetime(2026, 12, 28, 13, 0, tzinfo=JST)


@unittest.skipUnless(BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class NightCalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ts = ex.load.timescale()
        cls.eph = ex.load(str(BSP))

    def doc(self, days, now=NOW):
        # scan の 2 つ目は選ばれなかった理由。地点は渡していない(どの夜も、条件を通った地点が 0 の夜と同じ)
        scan = [(night(self.ts, self.eph, d), "not_in_top_n") for d in days]
        d = ej.highlights_record(ex.night_highlights(self.ts, self.eph, REF, scan, now))
        self.assertEqual(validate(d, SCHEMA["$defs"]["highlights"], SCHEMA), [])
        for g in d["calendar"].values():
            self.assertEqual(validate(g, SCHEMA["$defs"]["calendar_night"], SCHEMA), [])
        return d

    def test_peak_night_and_the_next(self):
        d = self.doc([date(2027, 1, 2), date(2027, 1, 3), date(2027, 1, 4)])
        top = next(s for s in d["showers"] if s["id"] == "quadrantids")
        self.assertEqual(top["night_date"], "2027-01-03")
        rows = {k: next(s for s in g["showers"] if s["id"] == "quadrantids") for k, g in d["calendar"].items()}
        self.assertEqual({k: r["nights_from_peak"] for k, r in rows.items()}, {"2027-01-02": -1, "2027-01-03": 0, "2027-01-04": 1})
        for r in rows.values():
            self.assertEqual((r["peak_time"], r["peak_night_date"], r["zhr"], r["caveat"]),
                             (top["peak_time"], "2027-01-03", top["zhr"], sh.METEOR_CAVEAT))
        # 極大の夜は、今ある showers の値と同じ。次の夜は、その夜の時刻
        self.assertEqual((rows["2027-01-03"]["radiant_start"], rows["2027-01-03"]["radiant_end"]), (top["radiant_start"], top["radiant_end"]))
        self.assertTrue(rows["2027-01-04"]["radiant_start"].startswith("2027-01-05T"))
        moon = d["calendar"]["2027-01-03"]["moon"]
        self.assertEqual((moon["illuminated_fraction"], moon["up_intervals"]), (top["moon_illuminated_fraction"], top["moon_up_intervals"]))

    def test_after_the_peak_has_passed(self):
        """極大(1/4 の昼)のあとに実行すると showers からは落ちるが、その夜の暦には残る。"""
        d = self.doc([date(2027, 1, 4)], now=datetime(2027, 1, 4, 18, 0, tzinfo=JST))
        self.assertNotIn("quadrantids", [s["id"] for s in d["showers"]])
        s = next(s for s in d["calendar"]["2027-01-04"]["showers"] if s["id"] == "quadrantids")
        self.assertEqual(s["nights_from_peak"], 1)

    def test_activity_period(self):
        """活動の期間(IMO 2027 年版)の中の夜だけ「活動期間中」。年をまたぐしぶんぎ座(12/28〜1/12)も、極大のあとも。"""
        days = [date(2026, 12, 27), date(2026, 12, 28), date(2027, 1, 4), date(2027, 1, 12), date(2027, 1, 13)]
        d = self.doc(days, now=datetime(2027, 1, 4, 18, 0, tzinfo=JST))
        rows = [next(s for s in d["calendar"][k.isoformat()]["showers"] if s["id"] == "quadrantids") for k in days]
        self.assertEqual([r["active"] for r in rows], [False, True, True, True, False])
        self.assertEqual({(r["active_start"], r["active_end"]) for r in rows}, {("2026-12-28", "2027-01-12")})
        self.assertEqual([r["active_text"] for r in rows],
                         [None, None, "しぶんぎ座流星群の活動期間中(極大は1月4日)", None, None])      # 文は極大の前後 3 夜まで(2026-12-17)

    def test_active_text_within_three_nights_of_the_peak(self):
        """「活動期間中」の文は、極大の夜(1/3)の前後 3 夜まで。外の夜も、期間のデータ(active)は残る。"""
        days = [date(2027, 1, 3) + timedelta(days=n) for n in (-4, -3, 0, 3, 4)]
        d = self.doc(days)
        rows = [next(s for s in d["calendar"][k.isoformat()]["showers"] if s["id"] == "quadrantids") for k in days]
        self.assertEqual([bool(r["active_text"]) for r in rows], [False, True, True, True, False])
        self.assertEqual([r["active"] for r in rows], [True] * 5)

    def test_every_shower_has_a_period_with_a_source(self):
        for s in sh.load_showers():
            self.assertTrue(s["active_from"] and s["active_to"], s["id"])
            self.assertIn("https://www.imo.net/", s["active_source"])

    def test_no_period_means_unknown(self):
        self.assertIsNone(sh.active_period({"id": "x"}, date(2027, 1, 3)))

    def test_night_without_a_site_keeps_the_moon(self):
        """極大が近い流星群の無い夜でも、月の条件は残る。前後 30 日より遠い流星群は入らない。"""
        d = self.doc([date(2027, 3, 1)], now=datetime(2027, 2, 28, 13, 0, tzinfo=JST))
        g = d["calendar"]["2027-03-01"]
        self.assertEqual(g["showers"], [])
        self.assertTrue(0.0 <= g["moon"]["illuminated_fraction"] <= 1.0)
        self.assertTrue(g["moon"]["up_intervals"])

    def test_existing_items_are_unchanged(self):
        """足しただけ: calendar を除いた値は、暦を作らないときと同じ。暗い時間帯が無い夜は null。"""
        n = night(self.ts, self.eph, date(2027, 1, 3))
        hl = ex.night_highlights(self.ts, self.eph, REF, [(n, None)], NOW)
        with_cal = ej.highlights_record(hl)
        without = ej.highlights_record({k: v for k, v in hl.items() if k != "calendar"})
        self.assertEqual({k: v for k, v in with_cal.items() if k != "calendar"}, {k: v for k, v in without.items() if k != "calendar"})
        self.assertEqual(without["calendar"], {})
        self.assertEqual(sh.night_calendar(ex, self.ts, self.eph, REF["lat"], REF["lon"], [(date(2027, 1, 3), None, None)], []),
                         {date(2027, 1, 3): None})
        self.assertLess(abs(hl["showers"][0]["peak_time"] - datetime(2027, 1, 4, 12, 34, tzinfo=JST)), timedelta(minutes=5))


if __name__ == "__main__":
    unittest.main()
