"""fuji_alignment.py と scripts/diamond_fuji.py の単体テスト(通信しない)。

答え合わせの値は、2026-12-23 に別の環境で同じ式を使って出したもの(日付は一致、時刻は 1 分以内)。公表された日付に合わせて式や定数を直さない。
パール富士は公表された日付と照らしていない(未照合)。"""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "scripts"):
    sys.path.insert(0, str(p))

import diamond_fuji as df  # noqa: E402
import fuji_alignment as fa  # noqa: E402

BSP = ROOT / "step1_astronomy" / "de421.bsp"
SPOTS = {s["id"]: s for s in fa.load_viewpoints()}


class DirectionTests(unittest.TestCase):
    def test_due_north_and_curvature(self):
        """真南・真北の地点では方位が 0・180 度。同じ高さでも、遠いほど地球の丸みで低く見える。"""
        s = dict(fa.SUMMIT, elevation_m=0.0)
        south = fa.summit_direction(s["lat"] - 0.5, s["lon"], 0.0, s)
        self.assertAlmostEqual(min(south["az_deg"], 360 - south["az_deg"]), 0.0, places=3)
        self.assertAlmostEqual(fa.summit_direction(s["lat"] + 0.5, s["lon"], 0.0, s)["az_deg"], 180.0, places=3)
        self.assertAlmostEqual(south["distance_m"], 55600, delta=300)
        self.assertAlmostEqual(south["alt_geometric_deg"], -0.25, delta=0.01)      # 中心角 0.5 度の半分だけ下がる
        self.assertAlmostEqual(south["alt_deg"] - south["alt_geometric_deg"], 0.13 / 2 * 0.5, delta=0.001)   # 大気差で少し上がる

    def test_separation(self):
        self.assertAlmostEqual(float(fa.separation([10.0], [0.0], 13.0, 4.0)[0]), 5.0, delta=0.01)

    def test_pressure(self):
        self.assertAlmostEqual(fa.pressure_mbar(0), 1013.25)
        self.assertAlmostEqual(fa.pressure_mbar(8400), 1013.25 / 2.718281828, delta=0.01)


class PeriodTests(unittest.TestCase):
    def row(self, day, sep, body="sun", frac=None, sun=-30.0):
        return {"body": body, "time": datetime(2027, 4, day, 6, 0, tzinfo=fa.JST), "separation_deg": sep, "radius_deg": 0.27,
                "illuminated_fraction": frac, "sun_alt_deg": sun}

    def test_consecutive_days_become_one_period(self):
        got = fa.periods([self.row(1, 0.2), self.row(2, 0.05), self.row(3, 0.1), self.row(9, 0.2)])
        self.assertEqual([(p["first"].day, p["last"].day, p["best"]["time"].day) for p in got], [(1, 3, 2), (9, 9, 9)])
        self.assertEqual(fa.periods([]), [])

    def test_pearl_limits(self):
        self.assertTrue(fa.worth_showing(self.row(1, 0.1)))
        self.assertTrue(fa.worth_showing(self.row(1, 0.1, "moon", 0.90, 2.9)))
        self.assertFalse(fa.worth_showing(self.row(1, 0.1, "moon", 0.89)))
        self.assertFalse(fa.worth_showing(self.row(1, 0.1, "moon", 0.99, 3.0)))


class ViewpointTests(unittest.TestCase):
    def test_table(self):
        self.assertEqual(len(SPOTS), len(fa.load_viewpoints()))
        for s in SPOTS.values():
            self.assertEqual(set(s), {"id", "name", "lat", "lon", "elevation_m", "direction", "coordinate_status", "published", "note"})
            self.assertIn(s["direction"], ("朝", "夕"))
            self.assertIn(s["coordinate_status"], ("confirmed", "unconfirmed"))
        self.assertIn("下山する明かりが必要", SPOTS["takao-summit"]["note"])

    def test_load_spot(self):
        self.assertEqual(df.load_spot("田貫湖")["id"], "tanuki-lake")            # 見る場所の表が先
        self.assertEqual(df.load_spot("takao-summit")["name"], "高尾山 山頂")
        self.assertAlmostEqual(df.load_spot("高尾山")["lat"], 35.631094)         # 星空の地点の一覧
        with self.assertRaises(SystemExit):
            df.load_spot("無い場所")


@unittest.skipUnless(BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class OverlapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from skyfield.api import load
        cls.ts, cls.eph = load.timescale(), load(str(BSP))

    def rows(self, spot, first, last, body="sun"):
        s = SPOTS[spot]
        return fa.find_overlaps(self.ts, self.eph, s["lat"], s["lon"], s["elevation_m"], first, last, body)

    def near(self, row, *when):
        self.assertLessEqual(abs(row["time"] - datetime(*when, tzinfo=fa.JST)), timedelta(seconds=90), row["time"])   # 表は分まで

    def test_takao_summit(self):
        got = self.rows("takao-summit", date(2026, 12, 10), date(2027, 1, 2))
        self.assertEqual([r["time"].date() for r in got], [date(2026, 12, 16) + timedelta(days=i) for i in range(12)])
        self.near(got[6], 2026, 12, 22, 16, 12)
        for r in got:
            self.assertLessEqual(r["separation_deg"], r["radius_deg"])
            self.assertEqual(r["motion"], "沈む")

    def test_tanuki_lake(self):
        got = self.rows("tanuki-lake", date(2027, 4, 15), date(2027, 4, 30)) + self.rows("tanuki-lake", date(2027, 8, 14), date(2027, 8, 29))
        self.assertEqual([r["time"].date() for r in got], [date(2027, 4, 22), date(2027, 4, 23), date(2027, 8, 21), date(2027, 8, 22)])
        for r, when in zip(got, ((4, 22, 6, 6), (4, 23, 6, 6), (8, 21, 6, 11), (8, 22, 6, 11))):
            self.near(r, 2027, *when)
            self.assertEqual(r["motion"], "昇る")

    def test_panoramadai(self):
        got = self.rows("yamanakako-panoramadai", date(2026, 10, 12), date(2026, 10, 27)) + \
            self.rows("yamanakako-panoramadai", date(2027, 2, 15), date(2027, 3, 2))
        self.assertEqual(len(got), 2)
        self.near(got[0], 2026, 10, 20, 16, 16)
        self.near(got[1], 2027, 2, 22, 16, 45)

    def test_standing_place_moves_the_date(self):
        """パノラマ台から南へ 400 m 動くと 10/17 になる(公表の 10/16 とのずれは、式ではなく立つ位置で説明できる)。"""
        s = SPOTS["yamanakako-panoramadai"]
        got = fa.find_overlaps(self.ts, self.eph, s["lat"] - 400 / 111000, s["lon"], s["elevation_m"], date(2026, 10, 12), date(2026, 10, 24), "sun")
        self.assertEqual([r["time"].date() for r in got], [date(2026, 10, 17)])

    def test_pearl(self):
        """月の計算値(公表された日付とは未照合)。"""
        for spot, when, frac in (("takao-summit", (2027, 8, 15, 2, 22), 0.94), ("yamanakako-panoramadai", (2027, 4, 20, 3, 25), 0.98),
                                 ("yamanakako-panoramadai", (2027, 8, 18, 4, 51), 1.00)):
            d = date(*when[:3])
            got = [r for r in self.rows(spot, d - timedelta(days=5), d + timedelta(days=5), "moon") if fa.worth_showing(r)]
            self.assertEqual(len(got), 1)
            self.near(got[0], *when)
            self.assertAlmostEqual(got[0]["illuminated_fraction"], frac, delta=0.006)

    def test_nothing_when_the_summit_is_north(self):
        """山頂が北にある地点では、太陽は重ならない。"""
        self.assertEqual(fa.find_overlaps(self.ts, self.eph, 34.9, 138.7274, 0.0, date(2026, 12, 21), date(2026, 12, 22), "sun"), [])


if __name__ == "__main__":
    unittest.main()
