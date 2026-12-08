"""星空レーダーの雲の新しい塗り方(MSM 優先・夜のうち、いちばん晴れる続きの 3 時間。report_map.night_cloud_best)のテスト(通信しない)。

利用者の決定(2026-12-09)。今までの塗り方(night_cloud・ECMWF だけ・夜全体の平均)のテストは tests/test_report_map.py のまま。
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
        old = rm.night_cloud(lambda la, lo: ecm, [self.FR], {"2026-10-17": W17})
        new = self.run_best(lambda la, lo: ecm, lambda la, lo: None)
        for k in ("status", "stopped", "points", "fetched", "seconds", "nights"):
            self.assertIn(k, new)
        self.assertEqual(new["nights"], old["nights"])                    # 夜じゅう同じ値なら、今までの平均と同じ
        self.assertEqual(new["source_text"], rm.CLOUD_SRC_ECMWF_ONLY)    # MSM が 1 点も取れない → ECMWF だけで同じ計算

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
                                      base.msm_nights(), True, cloud_paint="best")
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
        self.assertNotIn(rm.CLOUD_TEXT, maps["casual"])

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


if __name__ == "__main__":
    unittest.main()
