"""週末ページは、聞かれた夜(ページの夜)だけを出す(2026-12-12。通信しない)。

利用者の言葉: 「12/19(土)・12/20(日) の状況を聞いているのに星空レーダーが10日分も表示されています。
19〜20の場合はその日にち分だけ表示してほしい。ヤマビヨリはそのようになっていたような」
(ヤマビヨリの登山レーダーは、dates を指定したときはその日だけ。docs/report-map.md)

1. 星空レーダーのボタン・雲・ピンは、ページの夜の分だけ(ほかの夜は HTML に入れない)。夜が 1 つでもボタンは残す。
2. 最初に開く夜は、ページの夜のうち地点が 1 か所以上ある最初の夜。全部 0 件ならページの最初の夜。
   スクリプトを待たずに、作った HTML の見た目(押されたボタン・見える層・件数の 1 行)もその夜にする。
3. いちばん下の「全候補の一覧」もページの夜だけ(夜ごとの上位があるレポートは、カードと同じ地点・同じ順)。
4. 題の「今週末」は、日付に合う言葉(今週末・来週末・日付だけ)。
5. 「寒さ・安全」の文に月の名前を書かない。
"""
import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_radar_align as ra  # noqa: E402
import test_far_night_cloud as fc  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402

D17, D18, D20 = ra.D17, ra.D18, ra.D20


def data_of(part):
    return ra.data_of(part)


def report_of(maps, courses=None):
    """build_real_maps の出力 → weekend_page が読む形の report(レーダー・一覧に要る所だけ)。"""
    empty = {"condition_note": "", "weather_note": None, "empty_note": None, "candidates": []}
    return {"courses": courses or [dict(empty, id="casual"), dict(empty, id="hardcore")],
            "night_tops": wp.parse_night_tops(maps["all"]), "radars": rm.find_radars(maps["all"]), "moon": {},
            "target": "stars"}                                # ra.build は星空・星座モードの上位(スコアなし)


def chips(sec):
    return re.findall(r'class="hmap-chip" data-night="(\d+)" aria-pressed="(\w+)">([^<]+)<small>[^<]*</small><span>(\d+)か所', sec)


def layers(sec):
    """[(data-n, 見えているか)](雲の層とピンの層の両方)。"""
    return [(m.group(1), m.group(2) is None) for m in re.finditer(r'<g data-n="(\d+)"( style="display:none")?>', sec)]


class RadarOnlyPageNights(unittest.TestCase):
    def test_buttons_are_the_page_nights_only(self):
        _, maps = ra.build()
        self.assertEqual(rm.find_radars(maps["all"])[0]["nights"], [D17, D18, D20])
        sec = wp.render_radar(report_of(maps), [D18, D20])
        self.assertEqual([(c[0], c[2]) for c in chips(sec)], [("0", "10/18"), ("1", "10/20")])
        d = data_of(sec)
        self.assertEqual(len(d["n"]), 2)
        self.assertEqual([n["cnt"][:5] for n in d["n"]], ["10/18", "10/20"])
        self.assertEqual({n for n, _ in layers(sec)}, {"0", "1"})
        self.assertNotIn("10/17", sec)                       # ほかの夜のボタン・件数の文
        self.assertNotIn("土00", sec)                        # 10/17 だけの地点(ピンの名前)は HTML に無い
        self.assertIn("日0", sec)
        self.assertIn('style="--hmap-n:2"', sec)

    def test_other_nights_clouds_and_pins_are_not_in_the_html(self):
        _, maps = ra.build()
        part = rm.find_radars(maps["all"])[0]["html"]
        full = layers(part)
        one = rm.only_nights(part, [1], 0)
        self.assertEqual(len(layers(one)), len(full) // 3)  # 3 夜 → 1 夜(雲の層とピンの層のどちらも)
        self.assertLess(len(one), len(part))
        # 残した夜の層は、番号だけ振り直して中身は同じ
        body = lambda text, n: re.search(rf'<g data-n="{n}"(?: style="display:none")?>', text)  # noqa: E731
        a, b = body(part, 1), body(one, 0)
        self.assertEqual(part[a.end():rm._g_end(part, a.start())], one[b.end():rm._g_end(one, b.start())])

    def test_one_night_keeps_its_button(self):
        _, maps = ra.build()
        sec = wp.render_radar(report_of(maps), [D20])
        self.assertEqual([(c[0], c[1], c[2]) for c in chips(sec)], [("0", "true", "10/20")])
        self.assertEqual(data_of(sec)["start"], 0)
        self.assertNotIn("10/18", sec)

    def test_start_is_the_first_page_night_with_sites(self):
        # 10/18 は 0 件(日曜の地点なし)、10/20 は先の夜の地点あり → 10/20 で開く
        _, maps = ra.build(finals=ra.SAT)
        report = report_of(maps)
        d_all = data_of(rm.find_radars(maps["all"])[0]["html"])
        self.assertEqual(d_all["n"][1]["tc"][0], 0)
        self.assertGreater(d_all["n"][2]["tc"][0], 0)
        sec = wp.render_radar(report, [D18, D20])
        self.assertEqual(data_of(sec)["start"], 1)
        # スクリプトを待たずに、見た目も 10/20(押されたボタン・見える層・件数の 1 行)
        self.assertEqual([(c[0], c[1]) for c in chips(sec)], [("0", "false"), ("1", "true")])
        self.assertEqual(sorted({n for n, shown in layers(sec) if shown}), ["1"])
        self.assertRegex(sec, r'<p class="hmap-cnt">10/20\(火\)の夜: ')
        self.assertIn(f'<p class="hmap-sub hmap-fn">{rm.FAR_NOTE}</p>', sec)    # 先の夜の 1 行も 10/20 の分
        self.assertIn(f'<span class="hmap-lvn">{data_of(sec)["n"][1]["tc"][1]} か所</span>', sec)

    def test_all_empty_opens_the_first_page_night(self):
        _, maps = ra.build(finals=ra.SAT, outlooks=[])
        sec = wp.render_radar(report_of(maps), [D18, D20])
        d = data_of(sec)
        self.assertEqual([n["tc"][0] for n in d["n"]], [0, 0])
        self.assertEqual(d["start"], 0)
        self.assertIn(f'<p class="hmap-cnt">10/18(日)の夜: {rm.NIGHT_EMPTY}</p>', sec)
        self.assertEqual(sorted({n for n, shown in layers(sec) if shown}), ["0"])

    def test_unchanged_when_every_night_is_kept_and_the_start_is_the_same(self):
        _, maps = ra.build()
        part = rm.find_radars(maps["all"])[0]["html"]
        self.assertEqual(rm.only_nights(part, [0, 1, 2], data_of(part)["start"]), part)

    def test_start_matches_the_static_html_even_when_every_night_is_kept(self):
        # 今までの with_start は、データの start だけを変え、作った HTML の見た目は最初の夜のまま(12/12 が開いた実例)
        _, maps = ra.build()
        part = rm.find_radars(maps["all"])[0]["html"]
        moved = rm.only_nights(part, [0, 1, 2], 2)
        self.assertEqual(data_of(moved)["start"], 2)
        self.assertEqual(sorted({n for n, shown in layers(moved) if shown}), ["2"])
        self.assertRegex(moved, r'<p class="hmap-cnt">10/20')

    def test_report_body_is_unchanged(self):
        # レポート本体(--map real)は全部の夜を出す(変えない)
        _, maps = ra.build()
        self.assertEqual(len(data_of(maps["all"])["n"]), 3)


class MapHeading(unittest.TestCase):
    """2026-12-12(v1.4.1): 週末ページでは、節の <h2>星空レーダー</h2> の下に地図の中の見出しを重ねない。"""

    def test_weekend_page_has_no_map_heading(self):
        _, maps = ra.build()
        sec = wp.render_radar(report_of(maps), [D17, D18])
        self.assertIn(f"<h2>{rm.NAME}</h2>", sec)
        self.assertNotIn('class="hmap-h"', sec)
        self.assertEqual(sec.count(f">{rm.NAME}</h"), 1)            # 見出しは節の h2 だけ
        self.assertIn(f'<p class="hmap-tag">{rm.TAGLINE}</p>', sec)  # 説明の 1 行は残す
        self.assertIn(f"<title>{rm.NAME}</title>", sec)              # 図の <title> も残す

    def test_report_map_keeps_its_heading(self):
        _, maps = ra.build()
        self.assertIn(f'<h4 class="hmap-h">{rm.NAME}</h4>', maps["all"])   # レポート本体は今までどおり


class TableOnlyPageNights(unittest.TestCase):
    def test_table_is_the_page_nights_only_and_same_as_cards(self):
        tops, maps = ra.build()
        report = report_of(maps)
        t = wp.render_table(report, [D18, D20])
        self.assertNotIn("夜を問わず", t)
        self.assertNotIn("土00", t)                          # 10/17 の地点は出さない
        names = re.findall(r'rel="noopener">([^<]+)</a>', t)
        want = [c["name"] for d in ("2026-10-18", "2026-10-20") for k in ("casual", "hardcore")
                for c in report["night_tops"][d][k]]
        self.assertEqual(sorted(names), sorted(want))
        # カードと同じ順(コースごと、夜の順・その夜の順位順)
        hard = t[t.index("硬派コース"):]
        hard_names = re.findall(r'rel="noopener">([^<]+)</a>', hard)
        self.assertEqual(hard_names, [c["name"] for d in ("2026-10-18", "2026-10-20") for c in report["night_tops"][d]["hardcore"]])
        self.assertNotIn("None", t)

    def test_course_with_no_site_on_the_page_nights(self):
        _, maps = ra.build(finals=ra.SAT, outlooks=[])
        t = wp.render_table(report_of(maps), [D18])
        self.assertEqual(t.count(f'<p class="empty">{wp.TABLE_EMPTY}</p>'), 2)

    def test_far_night_cloud_matches_the_card(self):
        tops, maps = fc.build(fc.LatCache())
        report = report_of(maps)
        card = report["night_tops"]["2026-10-20"]["hardcore"][0]
        self.assertEqual(card["cloud_level"], "少ない")
        t = wp.render_table(report, [D20])
        block = wp.render_course_block(report["courses"][1], D20, 6, set(), set(), {}, True, report["night_tops"])
        self.assertIn(f"約{card['cloud_pct']}%", t)
        self.assertIn(f"約{card['cloud_pct']}%", block)
        self.assertIn(wp.FAR_CLOUD_TEXT["少ない"], t)

    def test_old_report_filters_candidates_by_date(self):
        c = {"id": "casual", "candidates": [
            {"rank": 1, "name": "甲", "municipality": "m", "date": "2026-10-17", "window": "21:00〜23:00", "obstruction_pct": 5,
             "alr": 1.0, "distance_km": 100, "score": 80, "maps_url": "https://x"},
            {"rank": 2, "name": "乙", "municipality": "m", "date": "2026-10-18", "window": "21:00〜23:00", "obstruction_pct": 9,
             "alr": 1.0, "distance_km": 100, "score": 70, "maps_url": "https://x"}]}
        report = {"courses": [c, {"id": "hardcore", "candidates": []}], "target": "milkyway"}
        t = wp.render_table(report, [D18])
        self.assertIn(">乙<", t)
        self.assertNotIn(">甲<", t)
        self.assertIn("(このページの夜 1件)", t)


class Title(unittest.TestCase):
    def test_words(self):
        gen = date(2026, 12, 12)                                       # 土曜
        self.assertEqual(wp.page_heading(gen, [date(2026, 12, 12), date(2026, 12, 13)]), "今週末の星空撮影")
        self.assertEqual(wp.page_heading(date(2026, 12, 10), [date(2026, 12, 12), date(2026, 12, 13)]), "今週末の星空撮影")
        self.assertEqual(wp.page_heading(gen, [date(2026, 12, 19), date(2026, 12, 20)]), "来週末の星空撮影")
        self.assertEqual(wp.page_heading(gen, [date(2026, 12, 26), date(2026, 12, 27)]), "星空撮影")   # 14 日先
        self.assertEqual(wp.page_heading(gen, [date(2026, 12, 15)]), "星空撮影")                     # 週末でない夜
        self.assertEqual(wp.page_heading(gen, [date(2026, 12, 19), date(2026, 12, 21)]), "星空撮影")  # 月曜を含む


class Page(fx.Base):
    def page(self, *argv):
        p = self.dir / "report_stars.html"
        p.write_text(tm.build("real"), encoding="utf-8")              # 生成 2026-10-17(土)
        out = self.dir / "w.html"
        if out.exists():
            out.unlink()
        code, _, err = self.run_wp("--out", str(out), *argv, report=p)
        self.assertEqual(code, 0, err)
        return out.read_text(encoding="utf-8")

    def heads(self, page):
        return re.search(r"<title>(.*?)</title>", page).group(1), re.search(r"<h1>(.*?)</h1>", page).group(1)

    def test_this_weekend(self):
        self.assertEqual(self.heads(self.page()), ("今週末の星空撮影 10/17-18", "今週末の星空撮影 — 10/17(土)・10/18(日)の夜"))

    def test_next_weekend(self):
        self.assertEqual(self.heads(self.page("--dates", "2026-10-24", "2026-10-25")),
                         ("来週末の星空撮影 10/24-25", "来週末の星空撮影 — 10/24(土)・10/25(日)の夜"))

    def test_date_only(self):
        self.assertEqual(self.heads(self.page("--dates", "2026-10-31", "2026-11-01"))[1], "星空撮影 — 10/31(土)・11/1(日)の夜")
        self.assertEqual(self.heads(self.page("--dates", "2026-10-20")), ("星空撮影 10/20", "星空撮影 — 10/20(火)の夜"))

    def test_no_month_in_the_safety_text(self):
        page = self.page()
        row = re.search(r'<th scope="row">寒さ・安全</th><td>(.*?)</td>', page).group(1)
        self.assertNotRegex(row, r"\d+月")
        self.assertNotIn("10月", page)
        self.assertIn("冬は路面の凍結にも注意してください。", row)

    def test_page_radar_and_table_are_the_page_night(self):
        page = self.page("--dates", "2026-10-18")
        sec = page[page.index('<section class="wk-radar">'):]
        sec = sec[:sec.index("</section>")]
        self.assertEqual([(c[0], c[2]) for c in chips(sec)], [("0", "10/18")])
        table = page[page.index("<h2>全候補の一覧</h2>"):]
        self.assertNotIn("10/17(土)", table[:table.index("</details>")])


if __name__ == "__main__":
    unittest.main()
