"""【試作】scripts/diamond_fuji.py の単体テスト(通信しない)。公表された日付との答え合わせはしていない(未確認)。"""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "scripts"):
    sys.path.insert(0, str(p))

import diamond_fuji as df  # noqa: E402

BSP = ROOT / "step1_astronomy" / "de421.bsp"


class DirectionTests(unittest.TestCase):
    def test_due_north_and_curvature(self):
        """真南・真北の地点では方位が 0・180 度。同じ高さでも、遠いほど地球の丸みで低く見える。"""
        s = dict(df.SUMMIT, elevation_m=0.0)
        south = df.summit_direction(s["lat"] - 0.5, s["lon"], 0.0, s)
        self.assertAlmostEqual(min(south["az_deg"], 360 - south["az_deg"]), 0.0, places=3)
        self.assertAlmostEqual(df.summit_direction(s["lat"] + 0.5, s["lon"], 0.0, s)["az_deg"], 180.0, places=3)
        self.assertAlmostEqual(south["distance_m"], 55600, delta=300)
        self.assertAlmostEqual(south["alt_deg"], -0.25, delta=0.01)      # 中心角 0.5 度の半分だけ下がる

    def test_separation(self):
        self.assertAlmostEqual(float(df._separation([10.0], [0.0], 13.0, 4.0)[0]), 5.0, delta=0.01)


@unittest.skipUnless(BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class OverlapTests(unittest.TestCase):
    def test_sun_passes_the_summit_near_the_solstice_from_takao(self):
        from skyfield.api import load
        s = df.load_spot("高尾山")
        rows = df.find_overlaps(load.timescale(), load(str(BSP)), s["lat"], s["lon"], s["elevation_m"], date(2026, 12, 21), date(2026, 12, 22), "sun")
        self.assertEqual([r["time"].date() for r in rows], [date(2026, 12, 21), date(2026, 12, 22)])
        for r in rows:
            self.assertLessEqual(r["separation_deg"], r["radius_deg"])
            self.assertEqual((r["motion"], r["time"].hour), ("沈む", 16))

    def test_nothing_when_the_summit_is_north(self):
        """山頂が北にある地点では、太陽は重ならない。"""
        from skyfield.api import load
        self.assertEqual(df.find_overlaps(load.timescale(), load(str(BSP)), 34.9, 138.7274, 0.0, date(2026, 12, 21), date(2026, 12, 22), "sun"), [])


if __name__ == "__main__":
    unittest.main()
