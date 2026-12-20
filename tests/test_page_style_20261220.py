"""ページの共通の決まり(biyori-concierge docs/page-style.md)に合わせた所のテスト(2026-12-20 指示書 biyori-auto 第1部)。通信しない。

- 色: 3 つのページ(探索レポート・週末ページ・星空ガイド)の基の色は星の色 #2E3A6B。
- 週末ページ: 先の夜(ECMWF だけ)のカードは小さく、黄色系の「先の夜」の印。カードの下に「時点 ・ 発信元」。出典は折りたたむ。
- エスケープ: レポートから写すフッターの断片と地図のかたまりに、スクリプトや外の読み込みを持ち込ませない。数の欄も escape する。
- 重さ: 1,500,000 バイト・data: URI 150 個の数え方。"""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import weekend_page as wp  # noqa: E402
from skyguide import render as sg  # noqa: E402

import test_weekend_page as T  # noqa: E402

JST = timezone(timedelta(hours=9))
STAR = "#2E3A6B"
FIX = ROOT / "tests" / "fixtures" / "sky_guide"


class Colors(unittest.TestCase):
    def test_one_base_color_in_the_three_pages(self):
        self.assertIn(f"--accent: {STAR};", gr.CSS)
        self.assertIn(f"--accent:{STAR};", wp.CSS)
        self.assertIn(f"--accent: {STAR};", (ROOT / "skyguide" / "sky_guide.css").read_text(encoding="utf-8"))

    def test_caution_red_and_certainty_yellow_in_the_weekend_page(self):
        self.assertIn("--warn:#B5452F;", wp.CSS)
        self.assertIn("--fcbg:#FFF4D6;", wp.CSS)
        self.assertIn(".tag.fc", wp.CSS)


class WeekendCards(T.Base):
    def test_source_line_under_each_card_and_folded_footer(self):
        page = T.Base.page(self)
        self.assertEqual(page.count('<p class="srcline">10/17時点 ・ ホシビヨリ(予報: Open-Meteo)</p>'), page.count('<article class="card'))
        foot = page.split("<footer>")[1]
        self.assertTrue(foot.startswith("<details><summary>出典・データについて</summary>"))

    def test_far_night_card_is_small_with_a_yellow_mark(self):
        c = {"name": "先の地点", "municipality": "市", "kind": "ecmwf", "window": "20:00〜04:00", "clear_sky_pct": 60,
             "score": None, "distance_km": 100, "alr": 2.0, "alr_rank_pct": None, "maps_url": "https://www.google.com/maps?q=1,2"}
        html = wp.render_card(c, 1, "casual", set(), set(), {}, wp.src_line(datetime(2026, 12, 19, 9, 0, tzinfo=JST)))
        self.assertIn('<article class="card small">', html)
        self.assertIn(f'<span class="tag fc">{wp.FAR_TAG}</span>', html)
        self.assertIn("12/19時点", html)

    def test_numbers_in_cards_are_escaped(self):
        c = {"name": "a", "municipality": "b", "window": "w", "best_time": "23:00", "clear_hours": 1.0, "obstruction_pct": "<b>1</b>",
             "score": None, "distance_km": 1, "alr": 2.0, "alr_rank_pct": None, "maps_url": "https://www.google.com/maps?q=1,2"}
        html = wp.render_card(c, "<i>1</i>", "casual", set(), set(), {})
        self.assertNotIn("<b>1</b>", html)
        self.assertNotIn("<i>1</i>", html)


class OwnFragments(unittest.TestCase):
    def test_footer_fragment_keeps_our_links_and_escapes_anything_else(self):
        ok = '気象予報 <a href="https://open-meteo.com/">Open-Meteo</a>'
        self.assertEqual(wp.own_fragment(ok), ok)
        for bad in ('<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<a href="javascript:alert(1)">x</a>',
                    '<a href="https://x" onclick="y">x</a>', '<iframe src="https://x"></iframe>',
                    '<a title="x>" onmouseover="alert(1)">x</a>', "<a href='https://x'>x</a>"):
            self.assertNotIn("<", wp.own_fragment(bad).replace("&lt;", ""), bad)

    def test_map_block_with_outside_loads_is_not_copied(self):
        for bad in ('<iframe src="https://x"></iframe>', '<img src="https://x/a.png">', '<a href="javascript:x">',
                    "<img src='https://x/a.png'>", "<img src=https://x/a.png>"):
            self.assertTrue(wp.RADAR_FOREIGN.search(bad), bad)
        for ok in ('<svg><image href="data:image/png;base64,AA"/></svg><script>var a=1;</script>',
                   '<img src="data:image/png;base64,AA">', "<img src='data:image/png;base64,AA'>",
                   '<script>var src = x; el.src = "a";</script>'):
            self.assertFalse(wp.RADAR_FOREIGN.search(ok), ok)


class SkyGuide(unittest.TestCase):
    def test_source_line_under_cards_and_folded_footer(self):
        data = json.loads((FIX / "senjogahara_20261009_data.json").read_text(encoding="utf-8"))
        comm = json.loads((FIX / "senjogahara_20261009_commentary.json").read_text(encoding="utf-8"))
        self.assertEqual(sg.src_line(data) if not data["generated_at"][:4].isdigit() else "", "")   # 日付の読めない作成日時は行を出さない
        data["generated_at"] = "2026-10-09T10:00:00+09:00"
        out = sg.render_html(data, comm)
        self.assertEqual(out.count(f'<p class="srcline">10月9日時点 ・ ホシビヨリ(予報: Open-Meteo)</p>'), len(comm["cards"]))
        self.assertIn('<footer id="footer">\n  <details><summary>出典・データについて</summary>', out)


class Weight(unittest.TestCase):
    def test_weight_counts_bytes_and_data_uris(self):
        page = '<img src="data:image/png;base64,AA"><img src="a.png">あ'
        self.assertEqual(wp.page_weight(page), (len(page.encode("utf-8")), 1))
        self.assertEqual((wp.MAX_BYTES, wp.MAX_DATA_URIS), (1_500_000, 150))


if __name__ == "__main__":
    unittest.main()
