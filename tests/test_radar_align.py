"""星空レーダーを登山レーダーにそろえる(2026-12-12。作業ブランチ feature/radar-align。通信しない)。

利用者の決定(2026-12-11 夜): 合わせられる所は合わせる。
- 期間: 予報のある全部の夜を描く。3 晩先まで(MSM)は今までと同じ値、その先は ECMWF で塗り、先の予報の 1 行を出す。
- 候補の選び方: 聞かれた夜ごとに、その夜の中の上位(順位の付け方は変えない)。ピンの番号はその夜のカードと同じ。
- 0 件の夜: 地図は雲だけで出し、「この夜は、条件を通った地点がありません。」。
"""
import contextlib
import io
import json
import re
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_courses as rc  # noqa: E402
import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as tm  # noqa: E402

JST = timezone(timedelta(hours=9))
D17, D18, D20 = date(2026, 10, 17), date(2026, 10, 18), date(2026, 10, 20)


def night(d, h0=21, h1=4):
    return SimpleNamespace(night_date=d, window_start=datetime(d.year, d.month, d.day, h0, tzinfo=JST),
                           window_end=datetime(d.year, d.month, d.day, h1, tzinfo=JST) + timedelta(days=1))


def final(name, muni, lat, lon, d=D17, clear_hours=5.0, obstruction=10.0, alr=2.0):
    c = fx.card(name, muni, lat, lon, night=d, clear_hours=clear_hours, obstruction=obstruction, alr=alr)
    c.requires_lift_access, c.moon_free_hours, c.lp_index = False, 6.0, 1.0
    return c


def outlook(name, muni, lat, lon, d=D20, alr=1.0, pct=40.0):
    return SimpleNamespace(night_date=d, site_name=name, municipality=muni, origin="curated", site_lat=lat, site_lon=lon,
                           requires_lift_access=False, visible_start=datetime(d.year, d.month, d.day, 21, tzinfo=JST),
                           visible_end=datetime(d.year, d.month, d.day, 23, 30, tzinfo=JST), lp_index=1.0, clear_sky_pct=pct,
                           moon_free_hours=5.0, score=0.0, alr=alr, alr_rank_pct=10.0)


# 17日(土)に条件のよい地点が 12 か所(全部の夜の上位 10 件は全部 17 日になる)。18日(日)は 3 か所。
SAT = [final(f"土{k:02d}", "魚沼市", 37.0 + k * 0.01, 139.2, D17, clear_hours=9.0 - k * 0.1) for k in range(12)]
SUN = [final(f"日{k}", "片品村", 36.9, 139.2 + k * 0.05, D18, clear_hours=3.0 - k * 0.1) for k in range(3)]
FAR = [outlook("先A", "南牧村", 36.95, 138.5, alr=0.5), outlook("先B", "川上村", 35.9, 138.6, alr=0.8)]


class FakeCache:
    """MSM は 17・18 日の夜だけ値がある(19 日 12 時まで)。ECMWF は 21 日まで。値はモデルごとに一定。"""

    def __init__(self, msm=20.0, ecmwf=70.0):
        self.msm, self.ecmwf, self.calls, self.call_count = msm, ecmwf, [], 0

    def get_hourly(self, lat, lon, model, forecast_days, variables):
        self.calls.append(model)
        self.call_count += 1
        end = datetime(2026, 10, 19, 12) if model == gr.MSM_MODEL else datetime(2026, 10, 22, 0)
        t, times, vals = datetime(2026, 10, 17, 0), [], []
        while t < end:
            times.append(t.isoformat(timespec="minutes"))
            vals.append(self.msm if model == gr.MSM_MODEL else self.ecmwf)
            t += timedelta(hours=1)
        return {"time": times, "cloud_cover": vals}


NIGHTS = [night(D17), night(D18), night(D20)]
REGIMES = {D17: "MSM", D18: "MSM", D20: "ECMWF"}


def tier2(finals):
    key = lambda f: gr.final_rank_key(f, "stars")  # noqa: E731
    casual = sorted([f for f in finals if gr.is_casual_site(f.site_name, f.municipality, f.site_lat, f.site_lon, False)],
                    key=key, reverse=True)[:gr.TOP_N_TIER2]
    return casual, sorted(finals, key=key, reverse=True)[:gr.TOP_N_TIER2]


def build(finals=SAT + SUN, outlooks=FAR, nights=NIGHTS, regimes=REGIMES, cache=None):
    tops = gr.night_tops(finals, outlooks, nights, regimes, "stars")
    c, h = tier2(finals)
    with contextlib.redirect_stdout(io.StringIO()):
        maps = gr.build_real_maps(cache or FakeCache(), c, h, finals, nights, True, tops=tops)
    return tops, maps


def data_of(part):
    m = re.search(r'<script type="application/json" class="hmap-data">(.*?)</script>', part, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class PerNightTops(unittest.TestCase):
    def test_top_of_each_night_even_when_the_overall_top_is_on_one_night(self):
        tops, _ = build()
        by = {t["night"]: t for t in tops}
        c, h = tier2(SAT + SUN)
        self.assertEqual({f.night_date for f in c + h}, {D17})           # 全部の夜の上位 10 件は全部 17 日
        self.assertEqual([f.site_name for f in by[D18]["casual"]], ["日0", "日1", "日2"])   # 18 日にも、その夜の上位
        self.assertEqual(len(by[D17]["casual"]), gr.TOP_N_TIER2)
        self.assertEqual(by[D20]["kind"], "ecmwf")
        self.assertEqual([o.site_name for o in by[D20]["hardcore"]], ["先A", "先B"])       # 光害の順(今の並べ方のまま)

    def test_tier2_is_a_prefix_of_the_night_order(self):
        tops, maps = build()
        c, _ = tier2(SAT + SUN)
        self.assertEqual([f.site_name for f in c], [f.site_name for f in tops[0]["casual"]][:len(c)])
        self.assertEqual(maps["numbers"]["casual"], list(range(1, len(c) + 1)))

    def test_cards_and_pins_have_the_same_numbers_per_night(self):
        _, maps = build()
        d = data_of(maps["all"])
        nights = rm.find_radars(maps["all"])[0]["nights"]
        self.assertEqual(nights, [D17, D18, D20])
        for i, dd in enumerate(nights):
            pins = sorted(p["n"] for p in d["n"][i]["s"] if p["t"] == 1)
            cards = maps["tops"][dd.isoformat()]
            nums = sorted({c["rank"] for c in cards["casual"] + cards["hardcore"]})
            self.assertEqual(pins, nums)


class Period(unittest.TestCase):
    def test_far_night_is_painted_with_ecmwf_and_has_the_far_note(self):
        _, maps = build()
        d = data_of(maps["all"])
        self.assertEqual([n.get("fnote") for n in d["n"]], ["", "", rm.FAR_NOTE])
        self.assertIn('class="hmap-sub hmap-fn" hidden', maps["all"])
        self.assertIn("fn.hidden=!D.n[night].fnote", maps["all"])

    def test_msm_nights_values_unchanged_by_adding_far_nights(self):
        fr = [rm.frame_for([{"lat": 37.0, "lon": 139.2}, {"lat": 36.0, "lon": 138.5}], {"lat": 35.681, "lon": 139.767})]
        win = lambda ns: {n.night_date.isoformat(): (n.window_start, n.window_end) for n in ns}  # noqa: E731
        cache = FakeCache()
        get = lambda m: (lambda lat, lon: cache.get_hourly(lat, lon, m, 0, ()))  # noqa: E731
        before = rm.night_cloud_best(get(gr.ECMWF_MODEL), get(gr.MSM_MODEL), fr, win(NIGHTS[:2]))
        after = rm.night_cloud_best(get(gr.ECMWF_MODEL), get(gr.MSM_MODEL), fr, win(NIGHTS))
        for k in ("2026-10-17", "2026-10-18"):
            self.assertEqual(before["nights"][k], after["nights"][k])
        self.assertEqual(set(after["nights"]["2026-10-20"].values()), {70.0})          # 先の夜は ECMWF の値
        self.assertEqual(set(before["nights"]["2026-10-17"].values()), {20.0})        # 3 晩先までは MSM の値

    def test_map_without_far_nights_has_the_old_script(self):
        _, maps = build(outlooks=[], nights=NIGHTS[:2], regimes={D17: "MSM", D18: "MSM"})
        self.assertNotIn("hmap-fn", maps["all"])
        self.assertIn(rm.JS.replace("%ID%", "hmap-all"), maps["all"])

    def test_listed_builder_is_unchanged_without_tops(self):
        with contextlib.redirect_stdout(io.StringIO()):
            a = gr.build_real_maps(tm.FakeCache(), fx.CASUAL, fx.HARDCORE, [], tm.msm_nights(), True)
            b = gr._build_real_maps_listed(tm.FakeCache(), fx.CASUAL, fx.HARDCORE, [], tm.msm_nights(), True)
        self.assertEqual(a, b)


class EmptyNight(unittest.TestCase):
    def test_night_with_no_sites_still_has_a_map(self):
        _, maps = build(finals=SAT, outlooks=[])
        d = data_of(maps["all"])
        nights = rm.find_radars(maps["all"])[0]["nights"]
        self.assertIn(D18, nights)
        self.assertEqual(d["n"][nights.index(D18)]["cnt"], f"10/18(日)の夜: {rm.NIGHT_EMPTY}")
        self.assertEqual(maps["tops"]["2026-10-18"]["casual"], [])

    def test_no_sites_at_all_still_draws_the_map_in_the_report(self):
        tops, maps = build(finals=[], outlooks=[])
        self.assertIn('<div class="hmap" id="hmap-all">', maps["all"])
        html_text = gr.render_tier2([], [], 0, 2, real_maps=maps, stars_mode=True)
        self.assertIn('<div class="hmap" id="hmap-all">', html_text)
        self.assertEqual(len(rc.parse_courses(rc.parse_html(html_text), True)), 2)


class Fit(unittest.TestCase):
    def test_far_sites_that_break_the_land_frame_are_left_out(self):
        origin = {"lat": gr.TOKYO_LAT, "lon": gr.TOKYO_LON}
        sites = [{"lat": 36.0, "lon": 139.0, "night": D17}, {"lat": 33.137, "lon": 139.767, "night": D17},
                 {"lat": 38.138, "lon": 138.39, "night": D17}, {"lat": 37.135, "lon": 136.68, "night": D17}]
        keep, drop = rm.fit_sites(sites, origin)
        self.assertTrue(rm.B.land_covers(rm.B.load_land(), rm.frame_for(keep, origin)))
        self.assertFalse(rm.B.land_covers(rm.B.load_land(), rm.frame_for(sites, origin)))
        self.assertEqual(keep[0], sites[0])
        self.assertTrue(drop)


class Cards(unittest.TestCase):
    def test_msm_card_matches_what_report_courses_reads(self):
        c = SAT[0]
        html_text = gr.render_candidate_group([c], "気軽コース TOP1", "n", "e", stars_mode=True)
        parsed = rc.parse_card(rc._find_all(rc.parse_html(html_text), "div", "cand-card")[0], "x", True)
        mine = gr.night_card(c, 1, "msm", True)
        self.assertEqual(mine.pop("kind"), "msm")
        self.assertEqual(mine, parsed)

    def test_weekend_page_uses_the_night_tops(self):
        tops, maps = build()
        report = {"courses": [{"id": "casual", "condition_note": "", "weather_note": None, "empty_note": None, "candidates": []},
                              {"id": "hardcore", "condition_note": "", "weather_note": None, "empty_note": None, "candidates": []}],
                  "night_tops": wp.parse_night_tops(maps["all"]), "radars": rm.find_radars(maps["all"]),
                  "moon": {}}
        sun = wp.render_night(D18, report, 6, set(), set(), {})
        self.assertIn("日0", sun)
        self.assertNotIn("上位", sun)
        far = wp.render_night(D20, report, 6, set(), set(), {})
        self.assertIn("にチャンス", far)
        self.assertIn(wp.FAR_CARDS_NOTE, far)
        empty = wp.render_course_block(report["courses"][0], date(2026, 10, 19), 6, set(), set(), {}, True, report["night_tops"])
        self.assertIn(wp.NIGHT_NOT_EXAMINED, empty)
        self.assertEqual(wp.radar_missing_nights(report, "all", [D17, D18, D20], [D17, D18]), [])

    def test_old_reports_keep_the_old_wording(self):
        course = {"id": "casual", "condition_note": "", "weather_note": None, "empty_note": None,
                  "candidates": [{"date": "2026-10-17"}]}
        self.assertIn("この夜の上位1件に入った地点はありません。", wp.render_course_block(course, D18, 6, set(), set(), {}))


if __name__ == "__main__":
    unittest.main()
