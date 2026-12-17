"""1 つの夜の一覧の近場の枠(near_quota.py。利用者の決定 2026-12-17 D16)。通信しない。"""
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import asked_night_map as anm  # noqa: E402
import generate_report as gr  # noqa: E402
import near_quota as nq  # noqa: E402

LAT, LON = gr.TOKYO_LAT, gr.TOKYO_LON
FAR, NEAR = (LAT + 2.0, LON), (LAT + 1.0, LON)      # 約 222 km・約 111 km


def pick(*near):
    """順位の順に近場かどうかを並べて、一覧に入る順位と、枠で入った順位。"""
    items = list(enumerate(near, 1))
    chosen, added = nq.pick(items, lambda x: x[1])
    return [i for i, _ in chosen], [i for i, _ in added]


class PickTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual((nq.LIST_SIZE, nq.NEAR_SLOTS, nq.NEAR_KM), (10, 5, 150.0))
        self.assertEqual(nq.LIST_SIZE, anm.TOP_N)

    def test_five_near_places_enter_and_the_order_stays(self):
        self.assertEqual(pick(*[False] * 12, *[True] * 8), ([1, 2, 3, 4, 5, 13, 14, 15, 16, 17], [13, 14, 15, 16, 17]))

    def test_unchanged_when_enough_are_already_near(self):
        self.assertEqual(pick(*[True] * 7, *[False] * 8), (list(range(1, 11)), []))

    def test_only_what_exists(self):
        self.assertEqual(pick(*[False] * 12, True), ([1, 2, 3, 4, 5, 6, 7, 8, 9, 13], [13]))
        self.assertEqual(pick(*[False] * 12), (list(range(1, 11)), []))
        self.assertEqual(pick(False, True), ([1, 2], []))
        self.assertEqual(pick(), ([], []))

    def test_near_is_by_distance_and_not_an_island(self):
        self.assertTrue(nq.is_near(*NEAR, "山", "町"))
        self.assertFalse(nq.is_near(*FAR, "山", "町"))
        self.assertFalse(nq.is_near(*NEAR, "浜", "神津島村"))

    def test_sakushima_is_an_island_but_nishio_is_not(self):
        """佐久島(愛知県西尾市)だけを離島に数える(利用者の決定 2026-12-17 D19)。週末ページの「離島」の札にも付く。"""
        import weekend_page as wp
        self.assertTrue(gr.is_island("佐久島", "西尾市"))
        self.assertFalse(gr.is_island("三ヶ根山", "西尾市"))
        self.assertFalse(gr.is_casual_site("佐久島", "西尾市", *NEAR))
        card = {"score": None, "distance_km": 270, "name": "佐久島", "municipality": "西尾市"}
        tags = lambda c: [t for _, t in wp.card_tags(c, "hardcore", set(), wp._islands(), {})]  # noqa: E731
        self.assertIn("離島(フェリー)", tags(card))
        self.assertNotIn("離島(フェリー)", tags(dict(card, name="三ヶ根山")))


class MarkTests(unittest.TestCase):
    def records(self, n_far, n_near):
        sites = [{"name": f"s{i}", "municipality": "町", "lat": la, "lon": lo} for i, (la, lo) in enumerate([FAR] * n_far + [NEAR] * n_near, 1)]
        recs = [{"site_id": s["name"], "status": "passed", "is_primary": True, "night_rank": i} for i, s in enumerate(sites, 1)]
        return recs, sites

    def test_marks_and_night_rank_is_untouched(self):
        recs, sites = self.records(12, 6)
        recs += [{"site_id": "ref", "status": "passed", "is_primary": False, "night_rank": 1}, {"site_id": "x", "status": "failed", "is_primary": True, "night_rank": None}]
        sites += [dict(sites[-1], name="ref"), dict(sites[-1], name="x")]
        before = [r["night_rank"] for r in recs]
        nq.mark(recs, sites)
        self.assertEqual([r["night_rank"] for r in recs], before)
        self.assertEqual({r["site_id"]: r["list_rank"] for r in recs if r["list_rank"]},
                         {**{f"s{i}": i for i in range(1, 6)}, **{f"s{i}": i - 7 for i in range(13, 18)}})
        self.assertEqual([r["site_id"] for r in recs if r["near_quota"]], [f"s{i}" for i in range(13, 18)])


class MapOrderTests(unittest.TestCase):
    """地図の番号は、答えの一覧(list_rank)と同じ地点・同じ順。"""

    def site(self, name, at, primary=True):
        return {"name": name, "muni": "町", "lat": at[0], "lon": at[1], "primary": primary}

    def test_same_list_and_reference_places_come_after(self):
        sites = [self.site("参考", NEAR, False)] + [self.site(f"遠{i}", FAR) for i in range(12)] + [self.site(f"近{i}", NEAR) for i in range(6)]
        out = anm.near_first(sites)
        self.assertEqual([s["name"] for s in out[:10]], [f"遠{i}" for i in range(5)] + [f"近{i}" for i in range(5)])
        self.assertEqual(sorted(s["name"] for s in out), sorted(s["name"] for s in sites))
        self.assertEqual(out[10]["name"], "参考")

    def test_night_sites_has_the_group(self):
        s = {"site_id": "a", "site_name": "a", "status": "passed", "night_rank": 1, "group": "reference"}
        data = {"site_index": [{"site_id": "a", "lat": LAT, "lon": LON}], "requested_nights": [{"night_date": "2026-12-19", "sites": [s]}]}
        self.assertFalse(anm.night_sites(data, date(2026, 12, 19))[0][0]["primary"])


if __name__ == "__main__":
    unittest.main()
