"""先の夜の地点も、雲を見て選ぶ(2026-12-12 朝。利用者の決定。作業ブランチ feature/radar-align。通信しない)。

利用者の決定:
1. 先の夜(MSM の範囲の外。ECMWF で塗る夜)の地点は、その夜の ECMWF の雲が少ない所から選ぶ。暗さと月の条件は今までどおり。
2. 全面が雲の夜は 0 件(「この夜は、条件を通った地点がありません。」。地図は雲だけ)。
3. 3 晩先まで(MSM の夜)の選び方は、1 つも変えない。
地図の雲と、地点を選ぶ雲は同じ値(report_map.cells_cloud は地図と同じ night_cloud_best をそのマスだけの枠で呼ぶ)。
"""
import contextlib
import io
import json
import math
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_radar_align as ra  # noqa: E402

D17, D18, D20 = ra.D17, ra.D18, ra.D20


class LatCache(ra.FakeCache):
    """MSM は 17・18 日の夜だけ(値 20)。ECMWF の雲は格子点の緯度で決まる:
    緯度 36.5 以上は 90(多い)、36.0〜36.5 は 45(半分ほど)、36.0 未満は 10(少ない)。all_value を渡すと全部その値。"""

    def __init__(self, all_value=None, fail_ecmwf=False):
        super().__init__()
        self.all_value, self.fail_ecmwf = all_value, fail_ecmwf

    def get_hourly(self, lat, lon, model, forecast_days, variables):
        h = super().get_hourly(lat, lon, model, forecast_days, variables)
        if model == gr.MSM_MODEL:
            return h
        if self.fail_ecmwf:
            return None
        v = self.all_value if self.all_value is not None else 90.0 if lat >= 36.5 else 45.0 if lat >= 36.0 else 10.0
        return dict(h, cloud_cover=[v] * len(h["cloud_cover"]))


# 先の夜(20 日)の候補。光害の順(今の並べ方)では、雲の厚い北の地点が先に来る
FAR = ([ra.outlook(f"北{k}", "魚沼市", 37.1 + k * 0.01, 139.0 + k * 0.3, alr=0.1 + k * 0.01) for k in range(4)]
       + [ra.outlook(f"中{k}", "秩父市", 36.1 + k * 0.01, 139.0 + k * 0.3, alr=0.5 + k * 0.01) for k in range(3)]
       + [ra.outlook(f"南{k}", "富士河口湖町", 35.4 + k * 0.01, 138.6 + k * 0.3, alr=0.8 + k * 0.01) for k in range(2)])


def build(cache, outlooks=FAR, finals=ra.SAT + ra.SUN, top=gr.TOP_N_TIER2, far=True):
    with contextlib.redirect_stdout(io.StringIO()):
        far_cloud, _ = gr.far_night_cloud(cache, outlooks, ra.NIGHTS, ra.REGIMES) if far else (None, None)
        tops = gr.night_tops(finals, outlooks, ra.NIGHTS, ra.REGIMES, "stars", top=top, far_cloud=far_cloud)
        c, h = ra.tier2(finals)
        maps = gr.build_real_maps(cache, c, h, finals, ra.NIGHTS, True, tops=tops)
    return tops, maps


def far_of(tops):
    return next(t for t in tops if t["night"] == D20)


class PickByCloud(unittest.TestCase):
    def test_clear_sites_are_picked_and_cloudy_ones_left_out(self):
        tops, _ = build(LatCache())
        t = far_of(tops)
        self.assertTrue(t["cloud"])
        names = [o.site_name for o in t["hardcore"]]
        self.assertEqual(names[:2], ["南0", "南1"])                  # 少ない(並びの順)
        self.assertFalse([n for n in names if n.startswith("北")])   # 多いは入れない

    def test_half_follows_only_when_clear_is_short(self):
        tops, _ = build(LatCache())
        self.assertEqual([o.site_name for o in far_of(tops)["hardcore"]], ["南0", "南1", "中0", "中1", "中2"])
        tops, _ = build(LatCache(), top=2)
        t = far_of(tops)
        self.assertEqual([o.site_name for o in t["hardcore"]], ["南0", "南1"])      # 少ないで足りる → 半分ほどは入れない
        self.assertEqual([o.site_name for o in t["others"]], ["中0", "中1", "中2"])   # ほかの主な地点にはなる

    def test_pick_by_cloud_keeps_the_order(self):
        items = ["a", "b", "c", "d", "e"]
        lv = {"a": 2, "b": 1, "c": 0, "d": None, "e": 0}
        self.assertEqual(rm.pick_by_cloud(items, lv.get, 3), (["c", "e", "b"], []))
        self.assertEqual(rm.pick_by_cloud(items, lv.get, 1), (["c"], ["e", "b"]))

    def test_all_cloud_night_has_no_sites_but_a_map(self):
        tops, maps = build(LatCache(all_value=95.0))
        t = far_of(tops)
        self.assertEqual((t["casual"], t["hardcore"], t["others"]), ([], [], []))
        d = ra.data_of(maps["all"])
        nights = rm.find_radars(maps["all"])[0]["nights"]
        i = nights.index(D20)
        self.assertEqual(d["n"][i]["cnt"], f"10/20(火)の夜: {rm.NIGHT_EMPTY}")
        self.assertIn(f'data-night="{i}" aria-pressed="false">10/20<small>(火)</small><span>0か所</span>', maps["all"])
        self.assertEqual(maps["tops"]["2026-10-20"]["hardcore"], [])
        self.assertIn('<g class="hmap-cw">', maps["all"])                          # 雲は塗る

    def test_without_cloud_values_the_night_is_not_filtered(self):
        tops, _ = build(LatCache(fail_ecmwf=True))
        t = far_of(tops)
        self.assertFalse(t["cloud"])
        self.assertEqual([o.site_name for o in t["hardcore"]][:4], ["北0", "北1", "北2", "北3"])   # 今までと同じ


class SameValueAsTheMap(unittest.TestCase):
    def test_no_far_pin_is_on_a_many_cell(self):
        cache = LatCache()
        tops, maps = build(cache)
        t = far_of(tops)
        listed = [{"lat": o.site_lat, "lon": o.site_lon} for o in t["casual"] + t["hardcore"]]
        listed += [{"lat": f.site_lat, "lon": f.site_lon} for f in ra.SAT + ra.SUN]
        fr = rm.frame_for(listed, {"lat": gr.TOKYO_LAT, "lon": gr.TOKYO_LON})
        get = lambda m: (lambda lat, lon: cache.get_hourly(lat, lon, m, 0, ()))  # noqa: E731
        n = ra.NIGHTS[2]
        painted = rm.night_cloud_best(get(gr.ECMWF_MODEL), get(gr.MSM_MODEL), [fr],
                                      {"2026-10-20": (n.window_start, n.window_end)})["nights"]["2026-10-20"]
        for o in t["casual"] + t["hardcore"]:
            v = painted[rm.cell_id(o.site_lat, o.site_lon)]
            self.assertLess(v, rm.B.CLOUD_MANY_PCT, o.site_name)
            self.assertEqual(t["levels"][o.site_name][1], v)                    # 選んだ値 = 塗った値

    def test_cells_cloud_equals_the_painted_value(self):
        cache = LatCache()
        get = lambda m: (lambda lat, lon: cache.get_hourly(lat, lon, m, 0, ()))  # noqa: E731
        win = {n.night_date.isoformat(): (n.window_start, n.window_end) for n in ra.NIGHTS}
        fr = rm.frame_for([{"lat": 37.3, "lon": 140.0}, {"lat": 35.2, "lon": 138.3}], {"lat": 35.681, "lon": 139.767})
        painted = rm.night_cloud_best(get(gr.ECMWF_MODEL), get(gr.MSM_MODEL), [fr], win)["nights"]
        ids = [c["id"] for c in rm.B.frame_cells(fr)]
        picked = rm.cells_cloud(get(gr.ECMWF_MODEL), get(gr.MSM_MODEL), ids, win)["nights"]
        self.assertEqual(painted, picked)

    def test_cloud_level_matches_the_map_legend(self):
        fr = rm.frame_for([{"lat": 36.0, "lon": 139.0}], {"lat": 35.681, "lon": 139.767})
        cell = rm.B.frame_cells(fr)[0]
        for v in (0, 29.9, 30, 30.1, 59.9, 60, 60.1, 100):
            got = rm.B.cloud_cells({cell["id"]: v}, {cell["id"]: cell}, fr)
            lv = [c[4] for c in got if c[4] is not None]
            self.assertEqual(lv, [rm.cloud_level(v)], v)
        self.assertIsNone(rm.cloud_level(None))

    def test_cell_id_is_the_map_cell(self):
        fr = rm.frame_for([{"lat": 36.13, "lon": 139.24}], {"lat": 35.681, "lon": 139.767})
        ids = {c["id"] for c in rm.B.frame_cells(fr)}
        self.assertIn(rm.cell_id(36.13, 139.24), ids)
        self.assertEqual(rm.cell_id(36.13, 139.24), f"g{math.floor(36.13 / 0.25)}_{math.floor(139.24 / 0.25)}")


class MsmNightsUnchanged(unittest.TestCase):
    def test_msm_nights_are_the_same_with_or_without_far_cloud(self):
        cache = LatCache()
        before, mb = build(cache, far=False)
        after, ma = build(LatCache())
        for b, a in zip(before, after):
            if b["kind"] == "msm":
                self.assertEqual(b, a)
        for d in ("2026-10-17", "2026-10-18"):
            self.assertEqual(mb["tops"][d], ma["tops"][d])                     # カード(週末ページが読む値)
        self.assertEqual(mb["numbers"], ma["numbers"])
        db, da = ra.data_of(mb["all"]), ra.data_of(ma["all"])
        strip = lambda ss: [{k: v for k, v in p.items() if k not in ("x", "y", "a")} for p in ss]  # noqa: E731
        for i in (0, 1):                                                        # 枠は全部の夜で 1 つなので、位置は比べない
            self.assertEqual(strip(db["n"][i]["s"]), strip(da["n"][i]["s"]))
            self.assertEqual(db["n"][i]["cnt"], da["n"][i]["cnt"])

    def test_far_cloud_is_not_read_for_msm_nights(self):
        cache = LatCache()
        with contextlib.redirect_stdout(io.StringIO()):
            far_cloud, cloud = gr.far_night_cloud(cache, FAR + [ra.outlook("17日", "x", 37.0, 139.0, d=D17)], ra.NIGHTS, ra.REGIMES)
        self.assertEqual(set(far_cloud), {"2026-10-20"})
        junk = {"2026-10-17": {}, "2026-10-18": {}}
        a = gr.night_tops(ra.SAT + ra.SUN, FAR, ra.NIGHTS, ra.REGIMES, "stars")
        b = gr.night_tops(ra.SAT + ra.SUN, FAR, ra.NIGHTS, ra.REGIMES, "stars", far_cloud=junk)
        self.assertEqual(a, b)


class Texts(unittest.TestCase):
    def test_pin_text_and_cards_say_how_cloudy(self):
        tops, maps = build(LatCache())
        d = ra.data_of(maps["all"])
        nights = rm.find_radars(maps["all"])[0]["nights"]
        far = d["n"][nights.index(D20)]["s"]
        texts = {p["nm"]: p["i"] for p in far}
        self.assertIn(rm.FAR_PICK_TEXT[0], texts["南0"])
        self.assertIn(rm.FAR_PICK_TEXT[1], texts["中0"])
        self.assertNotIn("雲では絞り込んでいません", "".join(texts.values()))
        cards = maps["tops"]["2026-10-20"]
        self.assertTrue(cards["cloud"])
        self.assertEqual([(c["name"], c["cloud_level"]) for c in cards["hardcore"]][2:3], [("中0", "半分ほど")])
        report = {"courses": [{"id": "hardcore", "condition_note": "", "weather_note": None, "empty_note": None,
                               "candidates": []}], "night_tops": wp.parse_night_tops(maps["all"]),
                  "radars": rm.find_radars(maps["all"]), "moon": {}}
        page = wp.render_course_block(report["courses"][0], D20, 6, set(), set(), {}, True, report["night_tops"])
        self.assertIn(wp.FAR_CARDS_NOTE_CLOUD, page)
        self.assertNotIn(wp.FAR_CARDS_NOTE, page)
        self.assertIn("雲が半分ほどの予報", page)
        self.assertIn("雲が少ない予報", page)

    def test_other_main_sites_on_far_nights(self):
        _, maps = build(LatCache(), top=2)
        d = ra.data_of(maps["all"])
        nights = rm.find_radars(maps["all"])[0]["nights"]
        far = d["n"][nights.index(D20)]
        self.assertEqual(sorted(p["nm"] for p in far["s"] if p["t"] == 2), ["中0", "中1", "中2"])
        self.assertNotIn("北0", json.dumps(far, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
