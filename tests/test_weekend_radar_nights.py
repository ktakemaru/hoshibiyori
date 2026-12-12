"""週末ページの星空レーダー: このページの夜がコースの地図に無いときの理由の 1 行(2026-12-11。通信しない)。

一覧(気軽・硬派の上位)は全部の夜をまとめた上位なので、条件のよい夜に集まると、ほかの夜は一覧にも地図にも無い
(12/11 の実通信: 上位 10 件が全部土曜で、日曜を選べなかった)。地図に無い夜は、そのコースの地図の下に理由を 1 行で出す。
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402


class WeekendRadarNights(fx.Base):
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
        return out.read_text(encoding="utf-8")

    @staticmethod
    def block(page, course):
        """週末ページの星空レーダーの節の中の、そのコースの地図のかたまり(次の h3 か節の終わりまで)。
        course="all"(1 枚の地図。見出しなし。2026-12-11)なら節の全部。"""
        sec = page[page.index('<section class="wk-radar">'):]
        sec = sec[:sec.index("</section>")]
        if course == "all":
            return sec
        label = wp.RADAR_LABELS[course]
        i = sec.index(f"<h3>{label}</h3>")
        j = sec.find("<h3>", i + 4)
        return sec[i:j if j > 0 else len(sec)]

    @staticmethod
    def two_maps(text):
        """1 枚の地図のレポート → 2 枚だったときの形の目印(古いレポートの代わり。中身は同じかたまりを 2 回)。
        硬派コースの地図の夜は 10/17 だけにする(合成のレポートの硬派コースの一覧は 10/17 だけ)。"""
        r = rm.find_radars(text)[0]
        nights = ",".join(d.isoformat() for d in r["nights"])
        old = (rm.RADAR_BEGIN.format(gid="casual", nights=nights) + r["html"] + rm.RADAR_END.format(gid="casual")
               + rm.RADAR_BEGIN.format(gid="hardcore", nights="2026-10-17") + r["html"] + rm.RADAR_END.format(gid="hardcore"))
        new = rm.RADAR_BEGIN.format(gid="all", nights=nights) + r["html"] + rm.RADAR_END.format(gid="all")
        assert text.count(new) == 1
        return text.replace(new, old)

    def test_list_concentrated_on_one_night(self):
        # 気軽・硬派の一覧が全部 10/17(土)。既定のページの夜は 10/17(土)・10/18(日)
        text = tm.build("real", casual=fx.CASUAL[:2])
        self.assertEqual([r["nights"] for r in rm.find_radars(text)], [[fx.D17]])
        page = self.page(self.write(text))
        sec = self.block(page, "all")
        self.assertIn(wp.RADAR_NIGHT_NOT_LISTED_ALL.format(night="日曜の夜(10/18)"), sec)
        self.assertNotIn("土曜の夜(10/17)は", sec)
        # 地図そのもの(取り出したかたまり)は変えていない。2026-12-12(v1.4.1): 地図の中の見出し(hmap-h)だけは外す
        self.assertIn(wp.without_map_heading(rm.find_radars(text)[0]["html"]), page)

    def test_old_two_map_report_concentrated(self):
        # 2 枚だったときの古いレポート: 硬派コースの地図は 10/17 だけ → 硬派コースの地図の下に日曜の理由の 1 行
        page = self.page(self.write(self.two_maps(tm.build("real"))))
        self.assertEqual(re.findall(r'<div class="hmap" id="([^"]+)"', page), ["hmap-all", "hmap-all"])
        hard = self.block(page, "hardcore")
        self.assertIn(wp.RADAR_NIGHT_NOT_LISTED.format(night="日曜の夜(10/18)", n=len(fx.HARDCORE)), hard)
        self.assertNotIn("地図では選べません", self.block(page, "casual"))
        # 古いレポートでは、週末ページのカードの番号は今までどおり夜ごとに 1, 2, …(1 枚の地図の通しの番号にしない)
        self.assertEqual(re.findall(r'<div class="rank">(\d+)</div>', page), ["1", "2", "1", "2", "1"])

    def test_night_with_cards_but_not_in_the_map(self):
        # 日曜のカードはあるが、地図の夜に日曜が無い(描ける範囲の外だった)レポート
        text = tm.build("real").replace("course=all nights=2026-10-17,2026-10-18", "course=all nights=2026-10-17")
        page = self.page(self.write(text))
        sec = self.block(page, "all")
        self.assertIn(wp.RADAR_NIGHT_OUT_OF_RANGE.format(night="日曜の夜(10/18)"), sec)
        self.assertNotIn("一覧(全部の夜の上位", sec)

    def test_page_night_not_in_any_map_is_unchanged(self):
        # ページの夜がどの地図にも無いときは、今までどおり 1 行だけ(コースごとの行は出さない)
        page = self.page(self.write(tm.build("real")), "--dates", "2026-10-24", "2026-10-25")
        self.assertIn(wp.RADAR_OUT_OF_RANGE, page)
        self.assertNotIn("地図では選べません", page)

    def test_course_without_the_page_night_keeps_the_old_line(self):
        page = self.page(self.write(self.two_maps(tm.build("real"))), "--dates", "2026-10-18")
        self.assertIn(wp.RADAR_COURSE_NONE.format(label="硬派コース"), page)
        self.assertNotIn("地図では選べません", page)

    def test_missing_nights_helper(self):
        report = {"courses": [{"id": "casual", "candidates": [{"date": "2026-10-17"}, {"date": "2026-10-18"}]},
                              {"id": "hardcore", "candidates": [{"date": "2026-10-17"}]}]}
        self.assertEqual(wp.radar_missing_nights(report, "casual", [fx.D17, fx.D18], [fx.D17, fx.D18]), [])
        self.assertEqual(wp.radar_missing_nights(report, "hardcore", [fx.D17], [fx.D17, fx.D18]),
                         [wp.RADAR_NIGHT_NOT_LISTED.format(night="日曜の夜(10/18)", n=1)])
        self.assertEqual(wp.radar_missing_nights(report, "casual", [fx.D17], [fx.D17, fx.D18]),
                         [wp.RADAR_NIGHT_OUT_OF_RANGE.format(night="日曜の夜(10/18)")])
        self.assertEqual(wp.radar_missing_nights(report, "unknown", [], [fx.D17]), [])
        self.assertEqual(wp.radar_missing_nights(report, "all", [fx.D17], [fx.D17, fx.D18]),       # 1 枚の地図: 両方のコースを見る
                         [wp.RADAR_NIGHT_OUT_OF_RANGE.format(night="日曜の夜(10/18)")])
        only17 = {"courses": [{"id": "casual", "candidates": [{"date": "2026-10-17"}]}, {"id": "hardcore", "candidates": []}]}
        self.assertEqual(wp.radar_missing_nights(only17, "all", [fx.D17], [fx.D17, fx.D18]),
                         [wp.RADAR_NIGHT_NOT_LISTED_ALL.format(night="日曜の夜(10/18)")])


if __name__ == "__main__":
    unittest.main()
