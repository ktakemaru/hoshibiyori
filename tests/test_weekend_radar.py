"""週末ページの星空レーダー(2026-12-11。利用者の決定 2026-12-10「週末ページに、レポートの星空レーダーを載せる」)のテスト(通信しない)。

- --map real のレポートだけ、地図のかたまりの前後に目印(HTML のコメント)が付く。--map schema には付かない。
- 週末ページは、目印で地図をそのまま取り出して載せる(最初に開く夜だけをページの夜に合わせる)。
- ページの夜が地図に無いときは 1 行。星空レーダーの無いレポートでは、ページに何も足さず、画面に 1 行。
"""
import json
import re
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402  (合成の --map real のレポートを作る build を借りる)


def build_milkyway_real():
    """天の川モードの --map real のレポート(合成)。"""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        real = gr.build_real_maps(tm.FakeCache(), fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + tm.OTHERS,
                                  tm.msm_nights(), False)
    nights = fx.moon_nights()
    icons = {n.night_date: "🌓" for n in nights}
    gen = datetime.strptime("2026-10-17 11:20", "%Y-%m-%d %H:%M")
    return gr.render_html(SimpleNamespace(name="天の川銀河中心"), gen, nights, icons, {}, 0, 3, fx.CASUAL, fx.HARDCORE,
                          "首都圏は晴れ間が多い見込みです。", {}, [], {}, "概況", target_mode="milkyway", real_maps=real)


def starts(page):
    return [json.loads(m.replace("<\\/", "</"))["start"] for m in re.findall(r'class="hmap-data">(.*?)</script>', page, re.S)]


class Markers(unittest.TestCase):
    def test_real_report_has_markers_with_nights(self):
        html_text = tm.build("real")
        radars = rm.find_radars(html_text)
        # 2026-12-11(feature/radar-one-map): 気軽・硬派の 2 枚 → 1 枚(目印 course=all)
        self.assertEqual([r["course"] for r in radars], ["all"])
        self.assertEqual(radars[0]["nights"], [fx.D17, fx.D18])
        for r in radars:
            self.assertTrue(r["html"].startswith("<style>"))
            self.assertIn(f'<div class="hmap" id="hmap-{r["course"]}">', r["html"])
            self.assertTrue(r["html"].endswith("</script>"))

    def test_markers_only_wrap_the_map(self):
        html_text = tm.build("real")
        stripped = re.sub(r"<!-- hoshibiyori-radar:[^>]*-->", "", html_text)
        self.assertEqual(html_text.count("<!-- hoshibiyori-radar:"), 2)      # 1 枚の地図の前後(2026-12-11)
        self.assertEqual(tm.panel(stripped, "all"), tm.panel(html_text, "all"))

    def test_schema_report_has_no_markers(self):
        self.assertNotIn("hoshibiyori-radar", tm.build("schema"))
        self.assertEqual(rm.find_radars(tm.build("schema")), [])

    def test_with_start_changes_only_the_start(self):
        part = rm.find_radars(tm.build("real"))[0]["html"]
        self.assertEqual(rm.with_start(part, 0), part)
        moved = rm.with_start(part, 1)
        self.assertEqual(starts(moved), [1])
        a, b = re.sub(r'class="hmap-data">.*?</script>', "", part, flags=re.S), re.sub(r'class="hmap-data">.*?</script>', "", moved, flags=re.S)
        self.assertEqual(a, b)
        da = json.loads(re.search(r'class="hmap-data">(.*?)</script>', part, re.S).group(1).replace("<\\/", "</"))
        db = json.loads(re.search(r'class="hmap-data">(.*?)</script>', moved, re.S).group(1).replace("<\\/", "</"))
        da.pop("start"), db.pop("start")
        self.assertEqual(da, db)


class WeekendRadar(fx.Base):
    def write(self, text, name="report_stars.html"):
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return p

    def page(self, report, *argv):
        out = self.dir / "w.html"
        if out.exists():
            out.unlink()
        code, _, err = self.run_wp("--out", str(out), *argv, report=report)
        self.assertEqual(code, 0, err)
        return out.read_text(encoding="utf-8"), err

    def test_two_maps_and_first_night(self):
        page, err = self.page(self.write(tm.build("real")))         # 既定の夜は 10/17(土)・10/18(日)
        self.assertEqual(re.findall(r'<div class="hmap" id="([^"]+)"', page), ["hmap-all"])   # 1 枚(2026-12-11)
        self.assertEqual(starts(page), [0])
        self.assertIn("<h2>星空レーダー</h2>", page)
        self.assertIn("🚗 気軽コース", page)
        self.assertIn("Natural Earth", page)
        self.assertIn("Open-Meteo", page)
        self.assertNotIn(wp.RADAR_MISSING, err)
        self.assertLess(page.index('class="wk-radar"'), page.index("土曜の夜"))   # 夜の一覧の前
        from collections import Counter
        dup = {k for k, n in Counter(re.findall(r'\bid="([^"]+)"', page)).items() if n > 1}
        self.assertEqual(dup, set())                # 1 枚なので、同じ id は無い(2 枚のときは凡例の斜線の見本 bmhx2 だけが重なった)

    def test_start_follows_the_page_night(self):
        page, _ = self.page(self.write(tm.build("real")), "--dates", "2026-10-18")
        self.assertEqual(re.findall(r'<div class="hmap" id="([^"]+)"', page), ["hmap-all"])
        # 2026-12-12: 地図にはページの夜(10/18)だけを残すので、その夜が 0 番目(前は 2 つの夜のうち 1 番目の [1])
        self.assertEqual(starts(page), [0])
        self.assertEqual(re.findall(r'class="hmap-chip" data-night="(\d+)" aria-pressed="(\w+)">([^<]+)<', page), [("0", "true", "10/18")])
        self.assertNotIn(wp.RADAR_COURSE_NONE.format(label="硬派コース"), page)

    def test_night_outside_the_map(self):
        page, _ = self.page(self.write(tm.build("real")), "--dates", "2026-10-24", "2026-10-25")
        self.assertNotIn('<div class="hmap"', page)
        self.assertIn(wp.RADAR_OUT_OF_RANGE, page)
        self.assertIn("<h2>星空レーダー</h2>", page)

    def test_report_without_radar_adds_nothing(self):
        page, err = self.page(self.write(tm.build("schema")))
        self.assertNotIn("wk-radar", page)
        self.assertNotIn("星空レーダー", page)
        self.assertEqual(err.count(wp.RADAR_MISSING), 1)

    def test_page_without_radar_is_the_page_of_the_same_report_without_markers(self):
        real = tm.build("real")
        page_real, _ = self.page(self.write(re.sub(r"<!-- hoshibiyori-radar:[^>]*-->", "", real)))
        self.assertNotIn("wk-radar", page_real)

    def test_milkyway_report(self):
        text = build_milkyway_real()
        self.assertEqual(len(rm.find_radars(text)), 1)                 # 1 枚(2026-12-11)
        page, _ = self.page(self.write(text, "report.html"))
        self.assertEqual(re.findall(r'<div class="hmap" id="([^"]+)"', page), ["hmap-all"])


if __name__ == "__main__":
    unittest.main()
