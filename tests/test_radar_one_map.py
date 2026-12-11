"""星空レーダーを 1 枚にまとめたときの番号の決まり(2026-12-11。作業ブランチ feature/radar-one-map。通信しない)。

番号(仮置き): 気軽コースが 1〜N、硬派コースはその続き。両方のコースに入っている (夜, 地点) は気軽コースの番号を使い、
硬派コースのカードにも同じ番号を出す。地図のピンとカードの番号は 1 対 1。地図の上ではコースを色・形で分けない。
"""
import contextlib
import io
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_map as rm  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402

PIN_RE = r'<g class="mk t1" data-k="\d+"[^>]*>.*?font-weight="700" fill="#F6C945">(\d+)</text>'


class Numbers(unittest.TestCase):
    def test_hardcore_continues_after_casual(self):
        self.assertEqual(gr.one_map_numbers(fx.CASUAL, fx.HARDCORE), ([1, 2, 3], [4, 5]))

    def test_same_site_same_night_uses_the_casual_number(self):
        hard = [fx.HARDCORE[0], fx.CASUAL[1], fx.HARDCORE[1]]          # 枝折峠(17日)は気軽コースの 2 番
        self.assertEqual(gr.one_map_numbers(fx.CASUAL, hard), ([1, 2, 3], [4, 2, 5]))
        sites = gr.one_map_sites(fx.CASUAL, hard)
        self.assertEqual(sorted(s["n"] for s in sites), [1, 2, 3, 4, 5])   # ピンは 1 つずつ(同じ地点は 1 本)
        info = {s["n"]: s["info"] for s in sites}
        self.assertTrue(info[2].startswith(gr.COURSE_NAMES_ON_MAP["both"] + "。"))
        self.assertTrue(info[1].startswith(gr.COURSE_NAMES_ON_MAP["casual"] + "。"))
        self.assertTrue(info[4].startswith(gr.COURSE_NAMES_ON_MAP["hardcore"] + "。"))

    def test_same_site_other_night_is_another_number(self):
        # 奥只見ダムの 18 日は気軽コースの 3 番。17 日の奥只見ダム(気軽の 1 番)とは別の (夜, 地点)
        self.assertEqual(gr.one_map_numbers(fx.CASUAL[:2], [fx.CASUAL[2]]), ([1, 2], [3]))

    def test_pins_and_cards_match_one_to_one(self):
        hard = [fx.HARDCORE[0], fx.CASUAL[1], fx.HARDCORE[1]]
        html_text = tm.build("real", hardcore=hard)
        cards = re.findall(r'<div class="cand-rank">(\d+)</div>', html_text)
        self.assertEqual(cards, ["1", "2", "3", "4", "2", "5"])         # 硬派コースの枝折峠のカードも 2
        pins = re.findall(PIN_RE, tm.panel(html_text, "all"))
        self.assertEqual(sorted(pins, key=int), sorted(set(cards), key=int))
        self.assertEqual(html_text.count('<div class="hmap" '), 1)

    def test_empty_casual_puts_the_map_in_the_hardcore_group(self):
        html_text = tm.build("real", casual=[])
        self.assertEqual(html_text.count('<div class="hmap" '), 1)
        hard = html_text[html_text.index("硬派コース TOP"):]
        self.assertIn('<div class="hmap" id="hmap-all">', hard)
        self.assertEqual(re.findall(r'<div class="cand-rank">(\d+)</div>', html_text), ["1", "2"])

    def test_one_colour_and_shape_on_the_map(self):
        p = tm.panel(tm.build("real"), "all")
        marks = re.findall(r'<g class="mk t1"[^>]*>(.*?)</g>', p, re.S)
        shapes = {re.sub(r">\d+</text>", "></text>", m) for m in marks}
        self.assertEqual(len(marks), 5)
        self.assertEqual(len(shapes), 1)                                 # 番号のほかは同じ絵(色・形)

    def test_schema_report_is_unchanged(self):
        self.assertEqual(tm.build(map_mode="schema"), fx.build_html("stars"))

    def test_build_real_maps_returns_one_map_and_numbers(self):
        with contextlib.redirect_stdout(io.StringIO()):
            maps = gr.build_real_maps(tm.FakeCache(), fx.CASUAL, fx.HARDCORE, [], tm.msm_nights(), True)
        self.assertEqual(sorted(k for k in maps if k != "sea"), ["all", "numbers"])
        self.assertEqual(maps["numbers"], {"casual": [1, 2, 3], "hardcore": [4, 5]})
        self.assertEqual([r["course"] for r in rm.find_radars(maps["all"])], ["all"])



class DarkGround(unittest.TestCase):
    """黒い地面と白い雲(2026-12-11。feature/radar-one-map の 2 つ目の commit)。biyori_map/ は変えずに report_map.py で描く。"""

    def test_colors(self):
        import biyori_map.base as B
        p = tm.panel(tm.build("real"), "all")
        self.assertIn(f'fill="{rm.DARK_LAND}" stroke="{rm.DARK_COAST}"', p)          # 陸地は黒
        self.assertIn(f'fill="{rm.CLOUD_WHITE}" fill-opacity="{rm.CLOUD_WHITE_OPACITY[1]}"', p)
        for old in (B.LAND, B.SEA, B.CLOUD, f'stroke="{B.RING}" stroke-width="0.8"', f'r="2" fill="{B.INK}"/>'):
            self.assertNotIn(old, p)

    def test_labels_on_dark(self):
        # 利用者の決定(2026-12-11): 黒い地面を入れる。黒の上の文字は、明るい文字に暗いふちどり(biyori_map の決まりのあとに書いて上書きする)
        import biyori_map.base as B
        self.assertTrue(rm.CSS.index(".hmap-svg .bm-rl{fill:#E4E2D8;stroke:#2C2C2A") > rm.CSS.index(B.CSS))
        self.assertIn(".hmap-svg .bm-lb{fill:#FFFFFF;stroke:#2C2C2A", rm.CSS)

    def test_biyori_map_and_schema_unchanged(self):
        import biyori_map.base as B
        self.assertEqual((B.LAND, B.SEA, B.CLOUD), ("#F4F1E6", "#D6E8F5", "#7C8FB0"))
        self.assertEqual(tm.build(map_mode="schema"), fx.build_html("stars"))


if __name__ == "__main__":
    unittest.main()
