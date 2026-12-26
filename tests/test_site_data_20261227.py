"""2026-12-27(本人の指示書 auto-20261227 第2部): 地点のデータの直し。通信しない。"""
import csv
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import explore_hoshibiyori as ex
import site_access as sa
import test_site_access as tsa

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


class NoEntry(unittest.TestCase):
    """2-3 [仮] 夜に入れない・休業中の地点。"""

    def raw(self):
        d = json.loads(Path(ex.STARGAZING_SPOTS_PATH).read_text(encoding="utf-8"))
        return {s["id"]: s for s in d["spots"] + d["viewpoint_reference"]}

    def test_never_listed(self):
        raw, s = self.raw(), sites()
        for i, name, why in (("viewpoint:4838416946", "辰ノ口展望台", "本人の確認 2026-12-26"),
                             ("curated_ext:030", "鋸南ほしふるキャンプ場", "https://kyonanhoshifuru-camp.jp/"),
                             ("viewpoint:8108770617", "石切山脈", "https://www.ishikiri-sanmyaku.com/")):
            self.assertEqual(s[i]["name"], name)
            self.assertIn(why, raw[i]["access_note"])
            self.assertFalse(any(sa.is_listed(sa.access_on(s[i], d), inc) for inc in (False, True) for d in ("2027-01-10", "2027-08-10")), name)

    def test_closed_over_the_new_year_only(self):
        s = sites()
        for i, first in (("curated:030", date(2026, 12, 30)), ("curated_ext:005", date(2026, 12, 29))):
            days = [date(2026, 12, 27) + timedelta(days=n) for n in range(12)]
            hidden = [d for d in days if not sa.is_listed(sa.access_on(s[i], d))]
            self.assertEqual((hidden[0], hidden[-1], len(hidden)), (first, date(2027, 1, 3), (date(2027, 1, 3) - first).days + 1), i)
            p = s[i]["closed_period"]
            self.assertTrue(p["source"].startswith("https://") and p["reason"] and p["checked_on"] == "2026-12-26", i)


@unittest.skipUnless(tsa.tci.BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class OthersAreTheSame(unittest.TestCase):
    """地点を外す前と後で、ほかの地点の値が同じ(作りものの 5 地点で探索を動かす)。"""
    NEW_MOON = tsa.tci.RequestedNightsTests.NEW_MOON
    explore = tsa.tci.RequestedNightsTests.explore
    doc = tsa.tci.RequestedNightsTests.doc

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)

    def run_with(self, **extra):
        rows = [dict(s, **(extra if s["id"] == "curated:a" else {})) for s in tsa.tci.SITES]
        with mock.patch.object(tsa.tci, "SITES", rows):
            result, _text, calls, cache = self.explore(self.NEW_MOON, "stars", [self.NEW_MOON.date()])
        return self.doc(result, "stars", cache, self.NEW_MOON), calls

    def test_values(self):
        md = self.NEW_MOON.strftime("%m-%d")
        a, calls = self.run_with()
        for extra in ({"access": "excluded"}, {"closed_period": {"from": md, "to": md}}):
            b, calls2 = self.run_with(**extra)
            self.assertEqual(calls, calls2)
            # 順位の番号だけは詰まるので外して比べる。closed_period はその夜だけ外れる
            strip = lambda rows: [{k: v for k, v in x.items() if "rank" not in k} for x in rows if x["site_id"] != "curated:a"]     # noqa: E731
            for key in ("finals", "outlooks"):
                self.assertEqual(strip(a[key]), strip(b[key]), key)
            self.assertEqual(strip(a["requested_nights"][0]["sites"]), strip(b["requested_nights"][0]["sites"]))
            self.assertIn("curated:a", {x["site_id"] for x in a["requested_nights"][0]["sites"]})
            self.assertNotIn("curated:a", {x["site_id"] for x in b["requested_nights"][0]["sites"]})
