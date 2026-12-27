"""硬派コースの一覧の上の「番号は地図と同じです。…」の 1 行(2026-12-27 本人の指示)。番号と並びは変えない。通信しない。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_courses as rc  # noqa: E402
import test_radar_align as ra  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402
import test_weekend_page_nights as wn  # noqa: E402
import weekend_page as wp  # noqa: E402

SHARED = [fx.HARDCORE[0], fx.CASUAL[1], fx.HARDCORE[1]]      # 番号は 4・2・5


class Report(unittest.TestCase):
    def test_only_when_a_site_is_in_both_courses(self):
        page = tm.build("real", hardcore=SHARED)
        self.assertEqual(page.count(gr.NUMBER_NOTE), 1)
        at = page.index(gr.NUMBER_NOTE)
        self.assertGreater(at, page.index("硬派コース TOP"))
        self.assertLess(at, page.index('<div class="cand-rank">4</div>'))
        self.assertNotIn(gr.NUMBER_NOTE, tm.build("real"))                                  # 重なりが無い
        self.assertNotIn(gr.NUMBER_NOTE, tm.build("schema", hardcore=SHARED))               # 模式図は 1, 2, 3 … のまま

    def test_the_reader_of_the_report_is_not_disturbed(self):
        root = rc.parse_html(tm.build("real", hardcore=SHARED))
        note = rc._one(rc._find_all(root, "div", "cand-group")[1], "p", "group-note", "x").text()
        self.assertNotIn("番号は地図と同じ", note)

    def test_per_night_numbers(self):
        _, maps = ra.build()
        c, h = ra.tier2(ra.SAT + ra.SUN)
        both = {(x.night_date, x.site_name) for x in c} & {(x.night_date, x.site_name) for x in h}
        self.assertTrue(both)
        self.assertTrue(gr.has_shared_site(c, h, maps))
        self.assertTrue(gr.has_shared_site([], h, maps))                                    # 夜ごとの地図の気軽コースで見る
        names = {(d, k["name"]) for d, t in maps["tops"].items() for k in t["casual"]}
        self.assertFalse(gr.has_shared_site(c, [x for x in h if (x.night_date.isoformat(), x.site_name) not in names], maps))
        self.assertFalse(gr.has_shared_site(c, h, None))


class Weekend(unittest.TestCase):
    def test_each_night_has_it_only_when_shared(self):
        _, maps = ra.build()
        report = wn.report_of(maps)
        for d in (ra.D17, ra.D18, ra.D20):
            t = report["night_tops"][d.isoformat()]
            shared = {x["name"] for x in t["casual"]} & {x["name"] for x in t["hardcore"][:6]}
            with self.subTest(d):
                self.assertEqual(wp.render_night(d, report, 6, set(), set(), {}).count(wp.NUMBER_NOTE), 1 if shared else 0)
        t = report["night_tops"][ra.D17.isoformat()]
        t["casual"] = []
        self.assertNotIn(wp.NUMBER_NOTE, wp.render_night(ra.D17, report, 6, set(), set(), {}))

    def test_same_words(self):
        self.assertEqual(wp.NUMBER_NOTE, gr.NUMBER_NOTE)


if __name__ == "__main__":
    unittest.main()
