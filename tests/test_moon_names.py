"""moon_names.py(満月の呼び名・スーパームーン・中秋の名月)の単体テスト(通信しない)。

時刻・距離の値は 2026-12-23 に DE421 で別に計算したもの(時刻は 2 分、距離は 500km まで)。2020 年の値はよく知られた例
(日本時間の 10/2 がハーベストムーン、10/31 がブルームーン)。"""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_json_highlights import BSP, JST, REF, SCHEMA, night  # noqa: E402

import explore_hoshibiyori as ex  # noqa: E402
import explore_json as ej  # noqa: E402
import moon_names as mn  # noqa: E402
from test_explore_json import validate  # noqa: E402


def at(*a):
    return datetime(*a, tzinfo=JST)


class NameTests(unittest.TestCase):
    EQ = at(2027, 9, 23, 15)

    def test_month_names(self):
        times = [at(2027, m, 15) for m in range(1, 13)]
        got = [n for (n,) in mn.name_moons(times, self.EQ)]
        self.assertEqual(got, [mn.MONTH_NAMES[m] for m in range(1, 13)])
        self.assertEqual((got[0], got[8], got[9], got[11]), ("ウルフムーン", "ハーベストムーン", "ハンターズムーン", "コールドムーン"))

    def test_harvest_in_october(self):
        self.assertEqual(mn.name_moons([at(2028, 9, 4), at(2028, 10, 3), at(2028, 11, 2)], at(2028, 9, 22)), [["コーンムーン"], ["ハーベストムーン"], ["ビーバームーン"]])

    def test_second_full_moon_of_the_month(self):
        self.assertEqual(mn.name_moons([at(2027, 5, 1), at(2027, 5, 31), at(2027, 9, 20)], self.EQ), [["フラワームーン"], ["ブルームーン"], ["ハーベストムーン"]])
        self.assertEqual(mn.name_moons([at(2027, 9, 1), at(2027, 9, 30)], self.EQ), [["コーンムーン"], ["ハーベストムーン", "ブルームーン"]])

    def test_colour_names_always_have_the_note(self):
        for n in ("ピンクムーン", "ストロベリームーン"):
            self.assertIn("その色に見えるという意味ではありません", mn.color_note([n]))
        self.assertIsNone(mn.color_note(["バックムーン"]))

    def test_traditional(self):
        self.assertEqual([(x["name"], x["date"]) for x in mn.traditional_moons(date(2027, 9, 1), date(2027, 10, 31))],
                         [("中秋の名月", date(2027, 9, 15)), ("十三夜", date(2027, 10, 12))])
        self.assertEqual(mn.traditional_moons(date(2028, 9, 1), date(2028, 10, 31)), [])     # 表に無い年は出さない


@unittest.skipUnless(BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class CalculatedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ts, cls.eph = ex.load.timescale(), ex.load(str(BSP))
        cls.y2027 = mn.year_moons(cls.ts, cls.eph, 2027)

    def test_table(self):
        moons = mn.year_moons(self.ts, self.eph, 2026) + self.y2027
        for when, km, names in ((at(2026, 12, 24, 10, 28), 356738, ["コールドムーン", "スーパームーン"]),
                                (at(2027, 1, 22, 21, 17), 357644, ["ウルフムーン", "スーパームーン", "2027年でいちばん近い満月"]),
                                (at(2027, 2, 21, 8, 23), 363306, ["スノームーン"]),
                                (at(2027, 6, 19, 9, 44), 401952, ["ストロベリームーン"]),
                                (at(2027, 7, 19, 0, 44), 405979, ["バックムーン", "2027年でいちばん遠い満月"]),
                                (at(2027, 9, 16, 8, 3), 399353, ["ハーベストムーン"])):
            m = min(moons, key=lambda x: abs(x["time"] - when))
            self.assertLessEqual(abs(m["time"] - when), timedelta(minutes=2), when)
            self.assertAlmostEqual(m["distance_km"], km, delta=500)
            got = mn.labels(m)
            for n in names:
                self.assertIn(n, got)
            self.assertEqual("スーパームーン" in got, "スーパームーン" in names)
        self.assertIn("今年いちばん近い満月", mn.labels(self.y2027[0], 2027))
        self.assertEqual(sum(m["closest_of_year"] for m in self.y2027), 1)

    def test_known_year_2020(self):
        got = {m["time"].date(): m["names"] for m in mn.year_moons(self.ts, self.eph, 2020)}
        self.assertEqual((got[date(2020, 9, 2)], got[date(2020, 10, 2)], got[date(2020, 10, 31)]), (["コーンムーン"], ["ハーベストムーン"], ["ブルームーン"]))

    def test_view_night(self):
        """昼の満月は、近いほうの夜。夜の満月はその夜(日付が変わったあとは前の日に始まった夜)。"""
        see = lambda *a: mn.view_night(self.ts, self.eph, REF["lat"], REF["lon"], at(*a))  # noqa: E731
        self.assertEqual(see(2026, 12, 24, 10, 28), (date(2026, 12, 23), True))
        self.assertEqual(see(2026, 12, 24, 14, 0), (date(2026, 12, 24), True))
        self.assertEqual(see(2027, 1, 22, 21, 17), (date(2027, 1, 22), False))
        self.assertEqual(see(2027, 7, 19, 0, 44), (date(2027, 7, 18), False))

    def test_full_moons_have_the_moonrise(self):
        (m,) = mn.full_moons(self.ts, self.eph, REF["lat"], REF["lon"], date(2027, 1, 15), date(2027, 1, 28))
        self.assertEqual((m["view_night"], m["rise"]["time"].date()), (date(2027, 1, 22), date(2027, 1, 22)))
        self.assertTrue(45 < m["rise"]["az_deg"] < 90)
        self.assertEqual(mn.full_moons(self.ts, self.eph, REF["lat"], REF["lon"], date(2027, 1, 23), date(2027, 1, 28)), [])

    def test_json_calendar(self):
        """--json-out の暦: 満月の瞬間が入る夜だけ full_moon がある。今ある項目は変わらない。"""
        days = [date(2026, 12, 22), date(2026, 12, 23), date(2027, 1, 22)]
        scan = [(night(self.ts, self.eph, d), None) for d in days]
        doc = ej.highlights_record(ex.night_highlights(self.ts, self.eph, REF, scan, at(2026, 12, 20, 13)))
        self.assertEqual(validate(doc, SCHEMA["$defs"]["highlights"], SCHEMA), [])
        full = [doc["calendar"][d.isoformat()]["moon"]["full_moon"] for d in days]
        self.assertIsNone(full[0])
        self.assertEqual((full[1]["names"], full[1]["supermoon"], full[1]["view_night_date"]), (["コールドムーン"], True, "2026-12-23"))
        self.assertEqual((full[2]["names"], full[2]["closest_of_year"]), (["ウルフムーン"], True))
        self.assertEqual(full[2]["time"], doc["calendar"]["2027-01-22"]["moon"]["phase_event"]["time"])


if __name__ == "__main__":
    unittest.main()
