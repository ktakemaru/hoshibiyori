"""ページの共通の決まり(biyori-concierge docs/page-style.md)に合わせた所のテスト(2026-12-20 指示書 biyori-auto 第1部)。通信しない。

- 色: 3 つのページ(探索レポート・週末ページ・星空ガイド)の基の色は星の色 #2E3A6B。
- 週末ページ: 先の夜(ECMWF だけ)のカードは小さく、黄色系の「先の夜」の印。カードの下に「時点 ・ 発信元」。出典は折りたたむ。
- エスケープ: レポートから写すフッターの断片と地図のかたまりに、スクリプトや外の読み込みを持ち込ませない。数の欄も escape する。
- 重さ: 2,500,000 バイト・data: URI 150 個の数え方。"""
import json
import re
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
        self.assertEqual((wp.MAX_BYTES, wp.MAX_DATA_URIS), (2_500_000, 150))
        self.assertEqual((gr.MAX_BYTES, gr.MAX_DATA_URIS), (wp.MAX_BYTES, wp.MAX_DATA_URIS))


class FollowupToneFc(T.Base):
    """2026-12-20 本人の決定 5: 予報の確かさの箱は tone fc(黄色系)。"""

    def test_fc_tone_is_accepted_and_drawn_yellow(self):
        o = json.loads(json.dumps(T.GOOD_COMMENTARY))
        o["verdict"].append({"title": "先の予報なので変わりやすい", "body": "粗い予報です。", "tone": "fc"})
        path = self.write_json("c_fc.json", o)
        page = self.page("--commentary", str(path))
        self.assertIn('<div class="box fc"><h3>先の予報なので変わりやすい</h3>', page)
        self.assertIn(".box.fc { background:var(--fcbg); border-color:var(--fc); }", page)

    def test_tones(self):
        self.assertEqual(wp.TONES, ("good", "neutral", "warn", "fc"))


class FollowupStarRadar(unittest.TestCase):
    def test_pin_is_star_color_and_far_night_pins_are_smaller(self):
        import report_map as rm
        import test_radar_align as RA
        self.assertEqual(rm.NIGHT, STAR)
        self.assertLess(rm.PIN_R_FAR, rm.PIN_R)
        _tops, maps = RA.build()
        part = maps["all"]
        far_i = rm.find_radars(part)[0]["nights"].index(RA.D20)
        groups = re.findall(r'<g data-n="(\d+)"(?: style="display:none")?>(<g class="mk.*?)</g></g>(?=<g data-n|<g class="bm-o|<g transform|<circle|$)', part, re.S)
        pins = {int(n): re.findall(r'<circle r="([\d.]+)" fill="#2E3A6B"', g) for n, g in groups}
        self.assertTrue(pins[far_i], pins)
        self.assertEqual(set(pins[far_i]), {str(rm.PIN_R_FAR)})          # 先の夜(ECMWF だけ)は小さいピン
        near = [v for k, v in pins.items() if k != far_i and v]
        self.assertTrue(near)
        self.assertTrue(all(set(v) == {str(rm.PIN_R)} for v in near))


class FollowupEmbed(unittest.TestCase):
    """2026-12-20 本人の決定 6: 探索レポートの天気図・ひまわりは data: URI の 1 ファイル。週末ページは data-src で照合する。"""

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "w").mkdir()
        (self.root / "w" / "a.png").write_bytes(T.PNG_BYTES)

    def test_relative_images_become_data_uris_and_keep_the_path_in_data_src(self):
        page = '<img src="w/a.png" alt="JMA地上天気図(実況)" loading="lazy"><img src="w/none.png" alt="x">'
        out = gr.embed_images(page, self.root)
        self.assertIn('<img src="data:image/png;base64,', out)
        self.assertIn('data-src="w/a.png" alt="JMA地上天気図(実況)"', out)
        self.assertIn('<img src="w/none.png" alt="x">', out)                 # 無いファイルはそのまま
        self.assertEqual(gr.page_weight(out)[1], 1)

    def test_weekend_page_matches_an_embedded_report(self):
        b = T.Base("run")
        b.setUp()
        try:
            rep = b.report.read_text(encoding="utf-8")
            emb = gr.embed_images(rep, b.dir)
            self.assertNotEqual(emb, rep)
            parsed = wp.parse_weather_map(wp.rc.parse_html(emb)) if hasattr(wp.rc, "parse_html") else None
            b.report.write_text(emb, encoding="utf-8")
            page = b.page()
            self.assertIn('src="data:image/png;base64,', page)
            self.assertNotIn("天気図の解説は未更新", page)                 # 照合が通り、解説が出る
            if parsed:
                self.assertEqual(parsed["srcs"], [p.relative_to(b.dir).as_posix() for p in b.images])
        finally:
            b.doCleanups()

    def test_heavy_page_drops_himawari_frames_first_and_notes_it(self):
        big = "data:image/png;base64," + "A" * 1_000_000
        fig = ('\n<figure class="wmap-card">\n<img src="{u}" data-src="h/{k}.png" alt="気象衛星ひまわり赤外画像({k})" loading="lazy">'
               '\n<figcaption>{k}(2026-12-19 09:40 JST)<br>雲域の割合 10%</figcaption>\n</figure>')
        page = ('<div class="wmap-row">' + "".join(fig.format(u=big, k=k) for k in ("2時間前", "1時間前", "現在")) + '</div>'
                '<footer class="page-footer"><details><summary>出典・データについて</summary></details></footer>')
        out, dropped = gr.fit_weight(page)
        self.assertEqual(dropped, ["2時間前(2026-12-19 09:40 JST)"])     # 1 枚外せば上限の内(古いコマから)
        self.assertLessEqual(gr.page_weight(out)[0], gr.MAX_BYTES)
        self.assertIn("※ ページの重さの上限(2.5MB)のため、次の画像を省きました: 2時間前(2026-12-19 09:40 JST)。", out)
        self.assertIn("(1時間前)", out)
        self.assertIn('<p class="attribution">ページの重さの上限', out)
        light, none = gr.fit_weight('<p>軽いページ</p>')
        self.assertEqual((light, none), ('<p>軽いページ</p>', []))


class FollowupShrink(unittest.TestCase):
    """2026-12-20 本人の決定 4: 重さの上限を超えたら、まず画像を縮めて残す。縮めても超えるときだけ外す。"""

    @staticmethod
    def png(seed, side=600):
        import random
        from io import BytesIO
        from PIL import Image
        im = Image.frombytes("L", (side, side), random.Random(seed).randbytes(side * side)).convert("RGB")
        out = BytesIO()
        im.save(out, "PNG")
        return out.getvalue()

    @staticmethod
    def fig(data, src, alt, cap):
        import base64
        u = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
        return (f'\n<figure class="wmap-card">\n<img src="{u}" data-src="{src}" alt="{alt}" loading="lazy">'
                f'\n<figcaption>{cap}<br>雲域の割合 10%</figcaption>\n</figure>')

    FOOT = '<footer class="page-footer"><details><summary>出典・データについて</summary></details></footer>'

    def page(self, figs, total):
        body = '<div class="wmap-row">' + "".join(figs) + '</div>'
        pad = total - gr.page_weight(body + self.FOOT)[0]
        return body + "<!--" + "x" * (pad - 7) + "-->" + self.FOOT

    def test_heavy_page_keeps_shrunk_images(self):
        hw = self.fig(self.png(1), "h/現在.png", "気象衛星ひまわり赤外画像(現在)", "現在(2026-12-19 09:40 JST)")
        page = self.page([hw], gr.MAX_BYTES + 50_000)
        self.assertIn("<!--xx", page)
        self.assertGreater(gr.page_weight(page)[0], gr.MAX_BYTES)
        out, dropped = gr.fit_weight(page)
        self.assertEqual(dropped, [])                                              # 外さない
        self.assertLessEqual(gr.page_weight(out)[0], gr.MAX_BYTES)
        self.assertIn('<img src="data:image/jpeg;base64,', out)                    # 縮めた JPEG で残る
        self.assertIn('data-src="h/現在.png" alt="気象衛星ひまわり赤外画像(現在)"', out)   # 元のパスは変えない
        self.assertNotIn("省きました", out)                                        # 縮めただけなら注記しない

    def test_himawari_is_shrunk_before_the_weather_map(self):
        wm = self.fig(self.png(2, 400), "w/jma_weathermap_now.png", "JMA地上天気図(実況)", "実況")
        hw = self.fig(self.png(3, 400), "h/現在.png", "気象衛星ひまわり赤外画像(現在)", "現在(2026-12-19 09:40 JST)")
        page = self.page([wm, hw], gr.MAX_BYTES + 50_000)
        self.assertIn("<!--xx", page)                                              # 画像のほかに詰め物がある(上限を 5 万バイトだけ超える)
        out, dropped = gr.fit_weight(page)
        self.assertEqual(dropped, [])
        self.assertIn('<img src="data:image/png;base64,', out)                     # 天気図はそのまま
        self.assertRegex(out, r'<img src="data:image/jpeg;base64,[^"]+" data-src="h/現在.png"')

    def test_too_heavy_even_after_shrinking_drops_the_image(self):
        hw = self.fig(self.png(4), "h/現在.png", "気象衛星ひまわり赤外画像(現在)", "現在(2026-12-19 09:40 JST)")
        base = gr.page_weight(hw)[0]
        out, dropped = gr.fit_weight(self.page([hw], gr.MAX_BYTES + base - 1000))   # 画像を除いても上限まで 1000 バイトしかない
        self.assertEqual(dropped, ["現在(2026-12-19 09:40 JST)"])
        self.assertLessEqual(gr.page_weight(out)[0], gr.MAX_BYTES)
        self.assertNotIn("data:image", out)
        self.assertIn("※ ページの重さの上限(2.5MB)のため、次の画像を省きました: 現在(2026-12-19 09:40 JST)。", out)

    def test_unreadable_images_are_left_as_they_are(self):
        page = '<img src="data:image/png;base64,QUFB" data-src="h/x.png" alt="気象衛星ひまわり赤外画像(現在)">'
        self.assertEqual(gr.shrink_images(page + "x" * gr.MAX_BYTES), (page + "x" * gr.MAX_BYTES, []))


class FollowupSrcLine(T.Base):
    def test_explore_report_has_a_source_line_under_the_tables_and_weather_after_cards(self):
        page = T.build_html(weather_map_html=self.wmap_block(self.images))
        line = '<p class="srcline">10月17日時点 ・ ホシビヨリ(予報: Open-Meteo)</p>'
        self.assertEqual(page.count(line), 2)                                     # 気軽コース・硬派コースの表の下
        wmap = page.index('<div class="wmap-block">')
        self.assertLess(page.index("気軽コース TOP"), page.index(line))
        self.assertLess(page.index(line), page.index("硬派コース TOP"))
        self.assertLess(page.index("硬派コース TOP"), wmap)                       # 地図・地点の表 → 天気の概況
        self.assertLess(page.rindex(line), wmap)


if __name__ == "__main__":
    unittest.main()
