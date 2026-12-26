"""2026-12-27(本人の指示書 auto-20261227 第2部): 地点のデータの直し。通信しない。"""
import csv
import json
import unittest
from datetime import date, timedelta
from pathlib import Path

import explore_hoshibiyori as ex
import site_access as sa

ROOT = Path(ex.STARGAZING_SPOTS_PATH).parent


def sites():
    return {s["id"]: s for s in ex.load_candidate_sites()}


class Okutama(unittest.TestCase):
    """2-1 奥多摩の駐車場(curated:028)。ID は変えない。"""

    NAME, POS = "奥多摩 水と緑のふれあい館 駐車場", (35.792673, 139.047245)

    def test_every_list_has_the_new_name_and_place(self):
        s = sites()["curated:028"]
        self.assertEqual((s["name"], s["lat"], s["lon"], s["elevation_m"]), (self.NAME, *self.POS, 539.63))
        for f in ("curated_spots.json", "stargazing_spots.json", "stargazing_spots.bm.json", "step7_geocoding/curated_spots_geocoded.json"):
            doc = json.loads((ROOT / f).read_text(encoding="utf-8"))
            row = next(x for x in (doc["spots"] if isinstance(doc, dict) else doc) if x["id"] == "curated:028")
            self.assertEqual((row["name"], row["lat"], row["lon"]), (self.NAME, *self.POS), f)

    def test_terrain_was_made_at_the_new_place(self):
        lines = (ROOT / "step2_terrain" / "horizon_curated028_50km.csv").read_text(encoding="utf-8").splitlines()
        self.assertIn("緯度35.792673, 経度139.047245", lines[1])
        rows = list(csv.DictReader(lines[2:]))
        self.assertEqual([int(r["azimuth_deg"]) for r in rows], list(range(360)))


class Municipality(unittest.TestCase):
    def test_yasumiba(self):
        """2-2 休場展望台(公式: https://www.city.hitachiomiya.lg.jp/kankou_guide/activity/sizen/page002937.html)。"""
        self.assertEqual(sites()["viewpoint:12478149403"]["municipality"], "常陸大宮市")
