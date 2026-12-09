"""星空レーダーの雲の新しい塗り方(MSM 優先・夜のうち、いちばん晴れる続きの 3 時間。report_map.night_cloud_best)と、
「雲の上」の印(見頃の区間の雲海指数 50 以上。地図のピン・凡例・吹き出し・カード)のテスト(通信しない)。

利用者の決定(2026-12-09)。今までの塗り方(ECMWF だけ・夜全体の平均)は、2026-12-09 夜の利用者の決定で消した。
その塗り方で確かめていたこと(マスの段階・時間帯の数え方・取れない点の斜線)は、新しい塗り方で同じことをここで確かめる。
"""
import contextlib
import io
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_courses as rc  # noqa: E402
import report_map as rm  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402
import test_report_map as base  # noqa: E402  (モジュールで読む。クラスを名前で読むと、そのテストもここで走るため)
from biyori_map import base as B  # noqa: E402

D17, D18 = fx.D17, fx.D18
W17 = base.WINDOWS[D17]          # 10/17 21:00 〜 10/18 4:00(8 時間)


def series(values_by_hour, start=datetime(2026, 10, 17, 0, 0), hours=72, default=None):
    """1 つの格子点の 1 時間ごとの cloud_cover。values_by_hour: {datetime: 値}。"""
    times, vals = [], []
    for k in range(hours):
        t = start + timedelta(hours=k)
        times.append(t.strftime("%Y-%m-%dT%H:%M"))
        vals.append(values_by_hour.get(t, default))
    return {"time": times, "cloud_cover": vals}


def night_hours(values, first=datetime(2026, 10, 17, 21)):
    """10/17 の夜の 21 時から 1 時間ごとの値の並び → {datetime: 値}。"""
    return {first + timedelta(hours=k): v for k, v in enumerate(values)}


class BestRun(unittest.TestCase):
    def test_best_three_hours(self):
        self.assertEqual(rm.best_run_mean([90, 80, 20, 10, 30, 100, 100, 100]), 20.0)
        self.assertEqual(rm.best_run_mean([50, 50, 50]), 50.0)

    def test_runs_with_missing_hours_are_not_used(self):
        self.assertEqual(rm.best_run_mean([0, None, 0, 0, 90, 90, 90]), 30.0)     # 欠けを含む続き(0・欠け・0)は使わない → 0・0・90 の 30
        self.assertIsNone(rm.best_run_mean([0, None, 0, 0, None, 0]))              # 使える続きが無い → 値なし

    def test_short_night_is_the_mean_of_all(self):
        self.assertEqual(rm.best_run_mean([10, 30]), 20.0)
        self.assertIsNone(rm.best_run_mean([10, None]))
        self.assertIsNone(rm.best_run_mean([]))

    def test_merge_prefers_msm(self):
        self.assertEqual(rm.merge_first([10, None, 30], [90, 80, 70, 60]), [10, 80, 30, 60])
        self.assertEqual(rm.merge_first(None, [1, 2]), [1, 2])

    def test_point_series_window(self):
        h = series(night_hours([5, 6, 7, 8, 9, 10, 11, 12]))
        self.assertEqual(rm.point_series(h, {"n": W17})["n"], [5, 6, 7, 8, 9, 10, 11, 12])

    def test_point_series_window_start_minutes_and_missing_hour(self):
        # tests/test_report_map.py の test_point_means_window_and_missing_hour から移した(2026-12-09 夜)。
        # 始まりの分は切り捨てて、その時から数える(21:30 → 21 時)。値の欠けた時刻は None のまま残す
        h = series(night_hours([70] * 8))
        w = {"n": (datetime(2026, 10, 17, 21, 30, tzinfo=base.JST), datetime(2026, 10, 18, 2, 0, tzinfo=base.JST))}
        self.assertEqual(rm.point_series(h, w)["n"], [70] * 6)                    # 21〜2 時の 6 時間
        h["cloud_cover"][h["time"].index("2026-10-17T23:00")] = None
        self.assertEqual(rm.point_series(h, w)["n"], [70, 70, None, 70, 70, 70])


class NightCloudBest(unittest.TestCase):
    FR = B.Frame([(35.0, 138.0), (36.0, 139.0)], pad_deg=0.0)

    def run_best(self, ecm, msm, **kw):
        return rm.night_cloud_best(ecm, msm, [self.FR], {"2026-10-17": W17}, **kw)

    def test_msm_hours_first_then_ecmwf(self):
        # ECMWF は夜じゅう 90 %。MSM は 21〜23 時だけ 10 %、それより後は値なし → いちばん晴れる 3 時間は 10 %
        ecm = series(night_hours([90] * 8))
        msm = series(night_hours([10, 10, 10]))
        cloud = self.run_best(lambda la, lo: ecm, lambda la, lo: msm)
        self.assertEqual(set(cloud["nights"]["2026-10-17"].values()), {10.0})
        self.assertEqual((cloud["status"], cloud["source_text"], cloud["best_hours"]), ("ok", rm.CLOUD_SRC_BEST, 3))
        self.assertEqual(cloud["msm_fetched"], cloud["points"])

    def test_same_shape_as_night_cloud(self):
        ecm = series(night_hours([45] * 8))
        new = self.run_best(lambda la, lo: ecm, lambda la, lo: None)
        for k in ("status", "stopped", "points", "fetched", "seconds", "nights"):
            self.assertIn(k, new)
        # 夜じゅう同じ値なら、全部のマスがその値(今までの塗り方の夜の平均と同じ値。今までの塗り方は 2026-12-09 夜に消した)
        self.assertEqual(new["nights"], {"2026-10-17": {c["id"]: 45.0 for c in B.frame_cells(self.FR)}})
        self.assertEqual(new["source_text"], rm.CLOUD_SRC_ECMWF_ONLY)    # MSM が 1 点も取れない → ECMWF だけで同じ計算

    def test_levels(self):
        # tests/test_report_map.py の test_night_mean_and_levels から移した(2026-12-09 夜)
        h = series(night_hours([45] * 8))
        cloud = self.run_best(lambda la, lo: h, lambda la, lo: h)
        self.assertEqual(cloud["status"], "ok")
        vals = cloud["nights"]["2026-10-17"]
        self.assertEqual(set(vals.values()), {45.0})
        self.assertEqual(len(vals), len(B.frame_cells(self.FR)))
        cells = B.cloud_cells(vals, {c["id"]: c for c in B.frame_cells(self.FR)}, self.FR)
        self.assertEqual({lv for *_, lv in cells}, {1})                # 45 % → 半分ほど

    def test_hatched_cells_when_a_point_is_missing(self):
        # tests/test_report_map.py の同じ名前のテストから移した(2026-12-09 夜)。ECMWF・MSM とも取れない点がある
        h = series(night_hours([80] * 8))
        get = lambda la, lo: None if (la, lo) == (35.5, 138.5) else h  # noqa: E731
        cloud = self.run_best(get, get)
        self.assertEqual(cloud["status"], "partial")
        vals = cloud["nights"]["2026-10-17"]
        self.assertEqual(len(vals), len(B.frame_cells(self.FR)) - 4)      # その点を四隅に持つ 4 マスは値なし(斜線)

    def test_msm_stopped_on_the_way_uses_ecmwf_for_the_rest(self):
        err = gr.OpenMeteoDailyLimitError("429 daily")
        n = {"msm": 0}
        ecm = series(night_hours([90] * 8))
        msm = series(night_hours([10] * 8))

        def get_msm(la, lo):
            n["msm"] += 1
            if n["msm"] > 3:
                raise err
            return msm
        cloud = self.run_best(lambda la, lo: ecm, get_msm, stop_errors=(gr.OpenMeteoDailyLimitError,))
        self.assertEqual((cloud["status"], cloud["msm_fetched"], cloud["source_text"]), ("ok", 3, rm.CLOUD_SRC_PARTIAL))
        self.assertIn("429", cloud["msm_stopped"])
        self.assertEqual(n["msm"], 4)                                    # 4 回目で止まり、残りは取りに行かない
        self.assertEqual(len(cloud["nights"]["2026-10-17"]), len(B.frame_cells(self.FR)))   # 値は全部のマスにある(ECMWF だけの所も)
        line = rm.summary_line(cloud)
        self.assertIn("MSM は途中でやめました(残りは ECMWF だけ)", line)

    def test_ecmwf_stopped_stops_everything(self):
        err = gr.OpenMeteoDailyLimitError("429 daily")
        calls = {"e": 0, "m": 0}

        def get_ecm(la, lo):
            calls["e"] += 1
            if calls["e"] > 5:
                raise err
            return series(night_hours([45] * 8))

        def get_msm(la, lo):
            calls["m"] += 1
            return None
        cloud = self.run_best(get_ecm, get_msm, stop_errors=(gr.OpenMeteoDailyLimitError,))
        self.assertEqual((cloud["status"], calls["m"]), ("partial", 0))
        self.assertIn("途中でやめました", rm.summary_line(cloud))

    def test_missing_hour_in_every_run_gives_no_value(self):
        ecm = series(night_hours([0, 0, None, 0, 0, None, 0, 0]))
        cloud = self.run_best(lambda la, lo: ecm, lambda la, lo: None)
        self.assertEqual(cloud["nights"]["2026-10-17"], {})               # どの続きにも欠けがある → 値なし(斜線)

    def test_summary_line_counts_new_calls(self):
        cnt = {"n": 0}

        def get(la, lo):
            cnt["n"] += 1
            return series(night_hours([45] * 8))
        cloud = self.run_best(get, get, call_count=lambda: cnt["n"])
        line = rm.summary_line(cloud)
        p = cloud["points"]
        self.assertIn(f"格子点 {p} 点のうち ECMWF {p} 点・MSM {p} 点を取得(状態 ok)", line)
        self.assertIn(f"新しく取った格子点 ECMWF {p} 点・MSM {p} 点(通信 {2 * p} 回)", line)
        self.assertIn("いちばん晴れる続きの 3 時間・MSM 優先", line)


class BuildRealMapsBest(unittest.TestCase):
    def build(self, cache, sea=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True, cloud_paint="best", sea=sea)
        return maps, out.getvalue()

    def test_cache_keys(self):
        cache = base.FakeCache()
        maps, out = self.build(cache)
        by_model = {}
        for lat, lon, model, days, variables in cache.calls:
            self.assertEqual(variables, gr.level_hourly_vars())
            self.assertAlmostEqual(lat / 0.25, round(lat / 0.25))
            self.assertAlmostEqual(lon / 0.25, round(lon / 0.25))
            by_model.setdefault((model, days), []).append((lat, lon))
        self.assertEqual(set(by_model), {(gr.ECMWF_MODEL, gr.ECMWF_MAX_FORECAST_DAYS), (gr.MSM_MODEL, gr.MSM_MAX_FORECAST_DAYS)})
        for pts in by_model.values():
            self.assertEqual(len(pts), len(set(pts)))                     # モデルごとに、同じ点を 2 回読まない
        self.assertEqual(by_model[(gr.ECMWF_MODEL, gr.ECMWF_MAX_FORECAST_DAYS)], by_model[(gr.MSM_MODEL, gr.MSM_MAX_FORECAST_DAYS)])
        self.assertIn("いちばん晴れる続きの 3 時間", out)
        self.assertIn(rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_BEST), maps["casual"])
        self.assertIn("夜じゅう晴れるという意味ではありません。", maps["casual"])
        self.assertIn("雲は予報です(今の観測ではありません)。", maps["casual"])
        self.assertIn("気象庁 MSM と ECMWF IFS 0.25 度", maps["casual"])
        self.assertNotIn("夜の暗い時間帯で平均したもの", maps["casual"])     # 今までの塗り方の説明の文(2026-12-09 夜に消した)は出ない

    def test_msm_failed_says_ecmwf_only(self):
        class NoMsm(base.FakeCache):
            def get_hourly(self, lat, lon, model, forecast_days, variables):
                if model == gr.MSM_MODEL:
                    self.calls.append((lat, lon, model, forecast_days, variables))
                    return None
                return super().get_hourly(lat, lon, model, forecast_days, variables)
        maps, out = self.build(NoMsm())
        self.assertIn(rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_ECMWF_ONLY), maps["casual"])
        self.assertIn(rm.CLOUD_SRC_ECMWF_ONLY, out)

    def test_rate_limit_in_ecmwf_still_renders(self):
        cache = base.FakeCache(fail_after=60, error=gr.OpenMeteoDailyLimitError("429 daily"))
        maps, out = self.build(cache)
        self.assertEqual(len(cache.calls), 61)
        self.assertTrue(all(c[2] == gr.ECMWF_MODEL for c in cache.calls))
        self.assertIn("状態 partial", out)
        self.assertIn('<div class="hmap" id="hmap-casual">', maps["casual"])


class SeaMark(unittest.TestCase):
    SEA = {(D17.isoformat(), "奥只見ダム"): 85.0, (D17.isoformat(), "枝折峠"): 49.9, (D17.isoformat(), "尾瀬"): 70.0}

    def build(self, sea):
        with contextlib.redirect_stdout(io.StringIO()):
            return gr.build_real_maps(base.FakeCache(), fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True, cloud_paint="best", sea=sea)

    def test_border(self):
        self.assertTrue(rm.sea_mark(50.0))
        self.assertFalse(rm.sea_mark(49.9))
        self.assertFalse(rm.sea_mark(None))

    def test_pin_ring_legend_and_sentence(self):
        maps = self.build(self.SEA)
        p = maps["casual"]
        self.assertEqual(maps["sea"], {(D17.isoformat(), "奥只見ダム")})          # 一覧の地点で印が付いたもの(49.9 は付かない)
        self.assertIn(rm.SEA_LEGEND, p)
        self.assertEqual(p.count(f'stroke="{rm.SEA_RING}" stroke-width="2"/><circle r="{rm.PIN_R}"'), 1 + 1)   # ピン 1 つ + 凡例
        self.assertIn(f'<circle r="{rm.OTHER_R + 3}" fill="none" stroke="{rm.SEA_RING}"', p)               # ほかの主な地点(尾瀬)にも輪
        self.assertIn(rm.SEA_SENTENCE.format(v=85.0), p)
        self.assertIn("雲海の上に出る見込みです(地点より下の雲 85 %)。地図の雲の色は地上から見上げた雲なので、この地点には当てはまりません。", p)
        self.assertNotIn("地点より下の雲 50 %", p)

    def test_no_sea_values_no_mark(self):
        maps = self.build(None)
        self.assertNotIn(rm.SEA_LEGEND, maps["casual"])
        self.assertNotIn(rm.SEA_RING, maps["casual"])
        self.assertNotIn("sea", maps)

    def test_card_badge_only_with_real_map(self):
        maps = self.build(self.SEA)
        nights = fx.moon_nights()
        icons = {n.night_date: "🌓" for n in nights}
        gen = datetime.strptime("2026-10-17 11:20", "%Y-%m-%d %H:%M")

        def page(real):
            return gr.render_html(base.SimpleNamespace(name="天の川銀河中心"), gen, nights, icons, {}, 0, 3, fx.CASUAL, fx.HARDCORE,
                                  "首都圏は晴れ間が多い見込みです。", {}, [], {}, "概況", target_mode="stars", real_maps=real)
        html_real = page(maps)
        self.assertEqual(html_real.count(rm.SEA_BADGE + "</span>"), 1)
        self.assertNotIn(rm.SEA_BADGE, page(None))
        self.assertEqual(page(None), fx.build_html("stars"))                      # --map real なしは今までと同じ
        # report_courses.py・weekend_page.py が、印つきのカードも今までどおり読める(印の無いページと同じ結果)
        with base.tempfile.TemporaryDirectory() as d:
            outs, weeks = [], []
            for k, html_text in enumerate((page(None), html_real)):
                p = Path(d) / "report_stars.html"
                p.write_text(html_text, encoding="utf-8")
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    code = rc.main(["--report", str(p), "--json-out", str(Path(d) / "c.json")], now=fx.SAT)
                outs.append((code, out.getvalue(), (Path(d) / "c.json").read_text(encoding="utf-8")))
                out_html = Path(d) / f"w{k}.html"
                args = ["--report", str(p), "--access-notes", str(Path(d) / "no.json"), "--weather-commentary", str(Path(d) / "no2.json"),
                        "--spots", str(Path(d) / "no3.json"), "--out", str(out_html)]
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    wcode = base.wp.main(args, now=fx.SAT)
                weeks.append((wcode, re.sub(r"w\d\.html", "", out_html.read_text(encoding="utf-8")) if out_html.exists() else None))
            self.assertEqual(outs[0][0], 0)
            self.assertEqual(outs[0], outs[1])
            self.assertIsNotNone(weeks[0][1])
            self.assertEqual(weeks[0], weeks[1])


class WideMap(unittest.TestCase):
    """2026-12-09 昼(仮 3): --map real のときだけ、図の枠を広げるクラスと CSS が付く。模式図のページは今までと同じ。"""

    def page(self, real):
        nights = fx.moon_nights()
        icons = {n.night_date: "🌓" for n in nights}
        gen = datetime.strptime("2026-10-17 11:20", "%Y-%m-%d %H:%M")
        return gr.render_html(base.SimpleNamespace(name="天の川銀河中心"), gen, nights, icons, {}, 0, 3, fx.CASUAL, fx.HARDCORE,
                              "首都圏は晴れ間が多い見込みです。", {}, [], {}, "概況", target_mode="stars", real_maps=real)

    def test_classes_and_css_only_with_real_map(self):
        with contextlib.redirect_stdout(io.StringIO()):
            maps = gr.build_real_maps(base.FakeCache(), fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True, cloud_paint="best")
        real = self.page(maps)
        self.assertEqual(real.count(f'<div class="tier2-layout {rm.WIDE_LAYOUT_CLASS}">'), 2)       # 気軽・硬派
        self.assertEqual(real.count(f'<div class="map-panel {rm.WIDE_PANEL_CLASS}">'), 2)
        self.assertIn(rm.WIDE_CSS, real)
        plain = self.page(None)
        self.assertNotIn("hmap-wide", plain)
        self.assertEqual(plain, fx.build_html("stars"))

    def test_wide_rules(self):
        """目標(幅 380 で 320 px 以上・幅 900 で 400 px 以上)に合う値になっていること(数字の確かめ)。
        幅 380: 380 − 本文の左右 40 − 段の枠の左 56・右 20・線 2 = 262、そこから左 48・右 14 広げて 324。
        幅 900: 段の中身 900 − 40 − 78 = 782。地図の列は 46 % と 416 px の大きい方 → 416(枠の中の送りの線 15 px を引いて 401)。"""
        self.assertIn("minmax(416px,46%)", rm.WIDE_CSS)
        self.assertIn(".map-panel.hmap-wide{margin:0 -14px 0 -48px}", rm.WIDE_CSS)
        self.assertGreaterEqual(380 - 40 - 78 + 48 + 14, 320)
        self.assertGreaterEqual(max(416, 0.46 * (900 - 40 - 78)) - 15, 400)      # 地図を画面に残すときの枠の中の送りの線 15 px を引いても 400 以上
        self.assertEqual(gr._wide(None, "x"), "")


if __name__ == "__main__":
    unittest.main()
