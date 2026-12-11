"""星空レーダーの雲の新しい塗り方(MSM 優先・夜のうち、いちばん晴れる続きの 3 時間。report_map.night_cloud_best)と、
「雲の上」の印(見頃の区間の雲海指数 50 以上。地図のピン・凡例・吹き出し・カード)のテスト(通信しない)。

利用者の決定(2026-12-09)。今までの塗り方(ECMWF だけ・夜全体の平均)は、2026-12-09 夜の利用者の決定で消した。
その塗り方で確かめていたこと(マスの段階・時間帯の数え方・取れない点の斜線)は、新しい塗り方で同じことをここで確かめる。
取る順は 2026-12-10(利用者の決定)から「MSM を全部の点 → ECMWF は MSM が欠けた点だけ」(EcmwfOnlyWhereMsmIsMissing)。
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

    def test_msm_stopped_on_the_way_stops_without_ecmwf(self):
        # 2026-12-10(利用者の決定): 取る順は MSM → ECMWF。MSM の途中で 429 を受けたら、そこでやめて ECMWF は取りに行かない
        # (止められたあとに通信を足さない)。取れた分だけを塗る
        err = gr.OpenMeteoDailyLimitError("429 daily")
        n = {"msm": 0, "ecm": 0}
        msm = series(night_hours([10] * 8))
        pts = rm.corner_points([self.FR])
        ok = 2 * sum(1 for p in pts if p[0] == pts[0][0]) + 1              # 南の 2 列と 1 点を取れたところで 429

        def get_msm(la, lo):
            n["msm"] += 1
            if n["msm"] > ok:
                raise err
            return msm

        def get_ecm(la, lo):
            n["ecm"] += 1
            return series(night_hours([90] * 8))
        cloud = self.run_best(get_ecm, get_msm, stop_errors=(gr.OpenMeteoDailyLimitError,))
        self.assertEqual((n["msm"], n["ecm"]), (ok + 1, 0))              # 429 を受けた所で止まり、残りも ECMWF も取りに行かない
        self.assertEqual((cloud["status"], cloud["msm_fetched"], cloud["fetched"], cloud["ecmwf_points"]), ("partial", ok, ok, 0))
        self.assertIn("429", cloud["stopped"])
        got = set(pts[:ok])
        painted = {c["id"] for c in B.frame_cells(self.FR)
                   if {(j, i) for j0, i0 in [tuple(int(v) for v in c["id"][1:].split("_"))]
                       for j, i in ((j0, i0), (j0 + 1, i0), (j0, i0 + 1), (j0 + 1, i0 + 1))} <= got}
        self.assertTrue(painted)
        self.assertEqual(cloud["nights"]["2026-10-17"], {k: 10.0 for k in painted})   # 四隅の MSM が取れたマスだけ。ほかは斜線
        self.assertIn("途中でやめました(ECMWF は取りに行きません)", rm.summary_line(cloud))

    def test_ecmwf_stopped_on_the_way_keeps_msm_for_the_rest(self):
        # ECMWF の途中で 429 を受けたら、残りの点は MSM だけで同じ計算をする(今までの「2 つめに取るほうの途中でやめたら、
        # 1 つめの値だけで計算する」と同じ扱い。2026-12-10 から 2 つめは ECMWF)
        err = gr.OpenMeteoDailyLimitError("429 daily")
        calls = {"e": 0, "m": 0}
        msm = series(night_hours([None, 30, 30, 30, 30, 30, 30, 30]))  # 21 時だけ MSM が無い → 全部の点で ECMWF が要る

        def get_ecm(la, lo):
            calls["e"] += 1
            if calls["e"] > 5:
                raise err
            return series(night_hours([0] * 8))

        def get_msm(la, lo):
            calls["m"] += 1
            return msm
        cloud = self.run_best(get_ecm, get_msm, stop_errors=(gr.OpenMeteoDailyLimitError,))
        p = cloud["points"]
        self.assertEqual((calls["m"], calls["e"]), (p, 6))
        self.assertEqual((cloud["status"], cloud["fetched"], cloud["ecmwf_points"], cloud["ecmwf_fetched"]), ("partial", 5, p, 5))
        self.assertIn("429", cloud["ecmwf_stopped"])
        self.assertIsNone(cloud["stopped"])
        vals = cloud["nights"]["2026-10-17"]
        self.assertEqual(len(vals), len(B.frame_cells(self.FR)))          # MSM だけの点も値がある(21 時を除いた続きの 3 時間)
        self.assertIn(30.0, vals.values())                                # 四隅とも MSM だけ = 30
        self.assertTrue(any(v < 30.0 for v in vals.values()))             # ECMWF で 21 時を埋めた点(0・30・30 の 20)を四隅に持つ
        self.assertIn("ECMWF は途中でやめました(残りは MSM だけ)", rm.summary_line(cloud))

    def test_missing_hour_in_every_run_gives_no_value(self):
        ecm = series(night_hours([0, 0, None, 0, 0, None, 0, 0]))
        cloud = self.run_best(lambda la, lo: ecm, lambda la, lo: None)
        self.assertEqual(cloud["nights"]["2026-10-17"], {})               # どの続きにも欠けがある → 値なし(斜線)

    def test_summary_line_counts_new_calls(self):
        # 2026-12-10: MSM がそろえば ECMWF は取らない。1 行は「MSM → MSM が欠けた点だけ ECMWF」の形
        cnt = {"n": 0}

        def get(la, lo):
            cnt["n"] += 1
            return series(night_hours([45] * 8))
        cloud = self.run_best(get, get, call_count=lambda: cnt["n"])
        line = rm.summary_line(cloud)
        p = cloud["points"]
        self.assertIn(f"格子点 {p} 点のうち MSM {p} 点を取得 / ECMWF は MSM が欠けた 0 点だけ(取得 0 点)(状態 ok)", line)
        self.assertIn(f"新しく取った格子点 MSM {p} 点・ECMWF 0 点(通信 {p} 回)", line)
        self.assertIn("いちばん晴れる続きの 3 時間・MSM 優先", line)

    def test_summary_line_counts_ecmwf_for_missing_points(self):
        cnt = {"n": 0}
        h = series(night_hours([45] * 8))

        def get_msm(la, lo):
            cnt["n"] += 1
            return None if (la, lo) == (35.5, 138.5) else h

        def get_ecm(la, lo):
            cnt["n"] += 1
            return h
        cloud = self.run_best(get_ecm, get_msm, call_count=lambda: cnt["n"])
        line = rm.summary_line(cloud)
        p = cloud["points"]
        self.assertIn(f"格子点 {p} 点のうち MSM {p - 1} 点を取得 / ECMWF は MSM が欠けた 1 点だけ(取得 1 点)(状態 ok)", line)
        self.assertIn(f"新しく取った格子点 MSM {p} 点・ECMWF 1 点(通信 {p + 1} 回)", line)


class EcmwfOnlyWhereMsmIsMissing(unittest.TestCase):
    """2026-12-10(利用者の決定): ECMWF は、MSM が欠けた点だけ取る。値の作り方は変えない。"""
    FR = NightCloudBest.FR

    def run_best(self, msm_for, ecm_for, **kw):
        calls = {"m": [], "e": []}

        def get_msm(la, lo):
            calls["m"].append((la, lo))
            return msm_for(la, lo)

        def get_ecm(la, lo):
            calls["e"].append((la, lo))
            return ecm_for(la, lo)
        cloud = rm.night_cloud_best(get_ecm, get_msm, [self.FR], {"2026-10-17": W17}, **kw)
        return cloud, calls

    def test_full_msm_never_reads_ecmwf(self):
        h = series(night_hours([20] * 8))
        cloud, calls = self.run_best(lambda la, lo: h, lambda la, lo: self.fail("ECMWF を取りに行った"))
        self.assertEqual((len(calls["m"]), calls["e"]), (cloud["points"], []))
        self.assertEqual((cloud["status"], cloud["fetched"], cloud["ecmwf_points"], cloud["source_text"]), ("ok", cloud["points"], 0, rm.CLOUD_SRC_BEST))
        self.assertEqual(set(cloud["nights"]["2026-10-17"].values()), {20.0})

    def test_only_missing_points_read_ecmwf_and_values_unchanged(self):
        a, b = (35.5, 138.5), (35.75, 138.25)
        full = series(night_hours([10] * 8))
        gap = series(night_hours([30, None, 30, 30, 30, 30, 30, 30]))   # 22 時(塗るのに使う時刻)が無い
        msm_for = lambda la, lo: None if (la, lo) == a else gap if (la, lo) == b else full  # noqa: E731
        ecm_for = lambda la, lo: series(night_hours([50] * 8)) if (la, lo) == a else series(night_hours([0] * 8))  # noqa: E731
        cloud, calls = self.run_best(msm_for, ecm_for)
        self.assertEqual(sorted(calls["e"]), sorted([a, b]))              # その 2 点だけ
        self.assertEqual((cloud["status"], cloud["ecmwf_points"], cloud["ecmwf_fetched"]), ("ok", 2, 2))
        self.assertEqual(cloud["source_text"], rm.CLOUD_SRC_PARTIAL)      # MSM を取れなかった点がある(説明の文は今までと同じ決め方)
        # 今までの作り方(時刻ごとに MSM → 無い時刻だけ ECMWF、いちばん晴れる続きの 3 時間、四隅の平均)で出した値と同じ
        point = {a: 50.0, b: rm.best_run_mean(rm.merge_first([30, None] + [30] * 6, [0] * 8))}
        self.assertEqual(point[b], 20.0)                                  # 30・0(ECMWF)・30
        expected = {}
        for c in B.frame_cells(self.FR):
            j, i = (int(v) for v in c["id"][1:].split("_"))
            corners = [point.get((round(jj * 0.25, 6), round(ii * 0.25, 6)), 10.0)
                       for jj, ii in ((j, i), (j + 1, i), (j, i + 1), (j + 1, i + 1))]
            expected[c["id"]] = round(sum(corners) / 4, 1)
        self.assertEqual(cloud["nights"]["2026-10-17"], expected)

    def test_missing_hours_outside_the_dark_window_do_not_read_ecmwf(self):
        # 暗い時間帯(21〜4 時)の外の時刻(20 時・5 時)だけが欠ける → ECMWF を取りに行かない
        h = series(night_hours([20] * 8))
        for t in ("2026-10-17T20:00", "2026-10-18T05:00"):
            h["cloud_cover"][h["time"].index(t)] = None
        cloud, calls = self.run_best(lambda la, lo: h, lambda la, lo: self.fail("ECMWF を取りに行った"))
        self.assertEqual((calls["e"], cloud["status"], cloud["ecmwf_points"]), ([], "ok", 0))

    def test_msm_rate_limit_reads_no_ecmwf(self):
        err = gr.OpenMeteoDailyLimitError("429 daily")

        def msm_for(la, lo):
            raise err
        cloud, calls = self.run_best(msm_for, lambda la, lo: self.fail("ECMWF を取りに行った"),
                                     stop_errors=(gr.OpenMeteoDailyLimitError,))
        self.assertEqual((len(calls["m"]), calls["e"]), (1, []))
        self.assertEqual((cloud["status"], cloud["nights"]["2026-10-17"]), ("failed", {}))
        self.assertIn("429", cloud["stopped"])

    def test_no_msm_at_all_reads_ecmwf_everywhere(self):
        # MSM が 1 点も取れない(429 ではない)→ 全部の点で ECMWF を取り、ECMWF だけで塗る。説明の文が変わる
        h = series(night_hours([45] * 8))
        cloud, calls = self.run_best(lambda la, lo: None, lambda la, lo: h)
        self.assertEqual(len(calls["e"]), cloud["points"])
        self.assertEqual((cloud["status"], cloud["msm_fetched"], cloud["ecmwf_fetched"]), ("ok", 0, cloud["points"]))
        self.assertEqual(cloud["source_text"], rm.CLOUD_SRC_ECMWF_ONLY)
        self.assertEqual(set(cloud["nights"]["2026-10-17"].values()), {45.0})


class BuildRealMapsBest(unittest.TestCase):
    def build(self, cache, sea=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True, sea=sea)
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
        # 2026-12-10: MSM が全部の点・全部の時刻でそろうので、ECMWF は読まない(MSM が欠けたときの ECMWF の読み方は下の test_msm_failed_says_ecmwf_only)
        self.assertEqual(set(by_model), {(gr.MSM_MODEL, gr.MSM_MAX_FORECAST_DAYS)})
        for pts in by_model.values():
            self.assertEqual(len(pts), len(set(pts)))                     # モデルごとに、同じ点を 2 回読まない
        self.assertIn("いちばん晴れる続きの 3 時間", out)
        self.assertIn(rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_BEST), maps["all"])
        self.assertIn("夜じゅう晴れるという意味ではありません。", maps["all"])
        self.assertIn("雲は予報です(今の観測ではありません)。", maps["all"])
        self.assertIn("気象庁 MSM と ECMWF IFS 0.25 度", maps["all"])
        self.assertNotIn("夜の暗い時間帯で平均したもの", maps["all"])     # 今までの塗り方の説明の文(2026-12-09 夜に消した)は出ない

    def test_msm_failed_says_ecmwf_only(self):
        class NoMsm(base.FakeCache):
            def get_hourly(self, lat, lon, model, forecast_days, variables):
                if model == gr.MSM_MODEL:
                    self.calls.append((lat, lon, model, forecast_days, variables))
                    return None
                return super().get_hourly(lat, lon, model, forecast_days, variables)
        cache = NoMsm()
        maps, out = self.build(cache)
        self.assertIn(rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_ECMWF_ONLY), maps["all"])
        # ECMWF は、MSM と同じ点を、探索と同じモデル・日数・変数の並びで読む(同じ点を 2 回読まない)
        msm_pts = [(c[0], c[1]) for c in cache.calls if c[2] == gr.MSM_MODEL]
        ecm = [c for c in cache.calls if c[2] == gr.ECMWF_MODEL]
        self.assertEqual([(c[0], c[1]) for c in ecm], msm_pts)
        self.assertEqual(len(msm_pts), len(set(msm_pts)))
        self.assertTrue(all((c[3], c[4]) == (gr.ECMWF_MAX_FORECAST_DAYS, gr.level_hourly_vars()) for c in ecm))
        self.assertIn(rm.CLOUD_SRC_ECMWF_ONLY, out)

    def test_rate_limit_in_msm_still_renders(self):
        # 2026-12-10: 先に取るのは MSM。MSM の途中で 429 → そこでやめ、ECMWF は取りに行かない
        cache = base.FakeCache(fail_after=60, error=gr.OpenMeteoDailyLimitError("429 daily"))
        maps, out = self.build(cache)
        self.assertEqual(len(cache.calls), 61)
        self.assertTrue(all(c[2] == gr.MSM_MODEL for c in cache.calls))
        self.assertIn("状態 partial", out)
        self.assertIn('<div class="hmap" id="hmap-all">', maps["all"])


class LimitText(unittest.TestCase):
    """2026-12-10(利用者の決定): 利用の上限で止められて、ECMWF が要る点で ECMWF が無いときだけ、雲の説明の文を実際に合う形にする。
    ほかの場合の文は 1 文字も変えない。"""
    FR = NightCloudBest.FR
    ERR = gr.OpenMeteoDailyLimitError("429 daily")
    OLD = ("MSM の値を取れなかった所は ECMWF だけ", "無い時刻は ECMWF", rm.CLOUD_SRC_ECMWF_ONLY)

    def run_best(self, get_ecm, get_msm):
        return rm.night_cloud_best(get_ecm, get_msm, [self.FR], {"2026-10-17": W17}, stop_errors=(gr.OpenMeteoDailyLimitError,))

    def msm_stops_after(self, ok, values):
        n = {"m": 0}

        def get_msm(la, lo):
            n["m"] += 1
            if n["m"] > ok:
                raise self.ERR
            return series(night_hours(values))
        return get_msm

    def ecm_stops_after(self, ok):
        n = {"e": 0}

        def get_ecm(la, lo):
            n["e"] += 1
            if n["e"] > ok:
                raise self.ERR
            return series(night_hours([0] * 8))
        return get_ecm

    def two_rows(self):
        pts = rm.corner_points([self.FR])
        return 2 * sum(1 for p in pts if p[0] == pts[0][0]) + 1             # 南の 2 列と 1 点を取れたところで 429

    def assert_no_old_words(self, text):
        for w in self.OLD:
            self.assertNotIn(w, text)

    def test_msm_stopped_says_limit(self):
        # MSM の途中で 429 → その先の点は値なし(斜線)。新しい文が出て、「ECMWF だけ」「無い時刻は ECMWF」とは言わない
        cloud = self.run_best(lambda la, lo: self.fail("ECMWF を取りに行った"), self.msm_stops_after(self.two_rows(), [10] * 8))
        self.assertEqual((cloud["status"], cloud["msm_fetched"], cloud["source_text"]), ("partial", self.two_rows(), rm.CLOUD_SRC_CUT_MSM))
        self.assertEqual(cloud["limit_text"], rm.CLOUD_CUT)               # 取れた点は MSM で時刻がそろう → MSM だけの計算の文は出ない
        vals = cloud["nights"]["2026-10-17"]
        self.assertTrue(0 < len(vals) < len(B.frame_cells(self.FR)))     # 値のあるマスと斜線のマスがある
        text = rm._cloud_text(cloud)
        self.assertEqual(text, rm.CLOUD_TEXT_BEST.format(h=3, src="MSM") + rm.CLOUD_CUT)
        self.assertIn("斜線のマスは雲の値を取れていません(雲が無いという意味ではありません)。", text)
        self.assert_no_old_words(text)

    def test_msm_stopped_with_missing_hours_says_msm_only(self):
        # MSM の途中で 429。取れた点にも、使う時刻(22 時)の MSM が無い → その点は MSM のある時刻だけで計算した、と書く
        cloud = self.run_best(lambda la, lo: self.fail("ECMWF を取りに行った"), self.msm_stops_after(self.two_rows(), [30, None] + [30] * 6))
        self.assertEqual(cloud["limit_text"], rm.CLOUD_CUT + rm.CLOUD_CUT_MSM_ONLY)
        self.assertEqual(set(cloud["nights"]["2026-10-17"].values()), {30.0})
        self.assert_no_old_words(rm._cloud_text(cloud))

    def test_ecmwf_stopped_with_points_left_says_limit(self):
        # ECMWF の途中で 429。ECMWF が要る点が残り、その点は MSM のある時刻だけで計算した
        msm = series(night_hours([None, 30, 30, 30, 30, 30, 30, 30]))     # 21 時だけ MSM が無い → 全部の点で ECMWF が要る
        cloud = self.run_best(self.ecm_stops_after(5), lambda la, lo: msm)
        self.assertEqual((cloud["ecmwf_fetched"], cloud["source_text"]), (5, rm.CLOUD_SRC_CUT_SOME))
        self.assertEqual(cloud["limit_text"], rm.CLOUD_CUT + rm.CLOUD_CUT_MSM_ONLY)
        self.assert_no_old_words(rm._cloud_text(cloud))

    def test_ecmwf_stopped_at_the_first_point_says_msm(self):
        msm = series(night_hours([None, 30, 30, 30, 30, 30, 30, 30]))
        cloud = self.run_best(self.ecm_stops_after(0), lambda la, lo: msm)
        self.assertEqual((cloud["ecmwf_fetched"], cloud["source_text"]), (0, rm.CLOUD_SRC_CUT_MSM))
        self.assertEqual(cloud["limit_text"], rm.CLOUD_CUT + rm.CLOUD_CUT_MSM_ONLY)

    def test_ecmwf_stopped_at_the_last_needed_point_still_says_limit(self):
        # ECMWF を取りに行くのは MSM が欠けた点だけなので、ECMWF の途中で止められると、止められた点そのものが「ECMWF が要るのに
        # 無い点」になる(残りの点がどれも MSM だけでそろう、という場合は起こらない)。最後の 1 点で止められても新しい文
        a, b = (35.5, 138.5), (35.75, 138.25)
        full = series(night_hours([10] * 8))
        gap = series(night_hours([30, None, 30, 30, 30, 30, 30, 30]))
        cloud = self.run_best(self.ecm_stops_after(1), lambda la, lo: gap if (la, lo) in (a, b) else full)
        self.assertEqual((cloud["ecmwf_points"], cloud["ecmwf_fetched"]), (2, 1))
        self.assertEqual(cloud["limit_text"], rm.CLOUD_CUT + rm.CLOUD_CUT_MSM_ONLY)
        self.assertEqual(cloud["source_text"], rm.CLOUD_SRC_CUT_SOME)

    def test_other_cases_keep_the_text(self):
        # ふだん・MSM が 1 点も取れない(429 ではない)・一部の点だけ ECMWF で埋めた → 文は前と同じ。足す文は無い
        h = series(night_hours([20] * 8))
        a = (35.5, 138.5)
        cases = [
            (lambda la, lo: h, lambda la, lo: h, rm.CLOUD_SRC_BEST),
            (lambda la, lo: h, lambda la, lo: None, rm.CLOUD_SRC_ECMWF_ONLY),
            (lambda la, lo: h, lambda la, lo: None if (la, lo) == a else h, rm.CLOUD_SRC_PARTIAL),
        ]
        for get_ecm, get_msm, src in cases:
            cloud = self.run_best(get_ecm, get_msm)
            self.assertEqual((cloud["source_text"], cloud["limit_text"]), (src, ""))
            self.assertEqual(rm._cloud_text(cloud), rm.CLOUD_TEXT_BEST.format(h=3, src=src))

    def test_rate_limit_in_msm_map_text(self):
        # レポートの地図の中の文(MSM の途中で 429。tests の BuildRealMapsBest.test_rate_limit_in_msm_still_renders と同じ形)
        cache = base.FakeCache(fail_after=60, error=self.ERR)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True)
        self.assertIn(rm.CLOUD_CUT, maps["all"])
        self.assertIn(rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_CUT_MSM), maps["all"])
        self.assert_no_old_words(maps["all"])
        self.assertIn("途中でやめました(ECMWF は取りに行きません)", out.getvalue())


class SeaMark(unittest.TestCase):
    SEA = {(D17.isoformat(), "奥只見ダム"): 85.0, (D17.isoformat(), "枝折峠"): 49.9, (D17.isoformat(), "尾瀬"): 70.0}

    def build(self, sea):
        with contextlib.redirect_stdout(io.StringIO()):
            return gr.build_real_maps(base.FakeCache(), fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True, sea=sea)

    def test_border(self):
        self.assertTrue(rm.sea_mark(50.0))
        self.assertFalse(rm.sea_mark(49.9))
        self.assertFalse(rm.sea_mark(None))

    def test_pin_ring_legend_and_sentence(self):
        maps = self.build(self.SEA)
        p = maps["all"]
        self.assertEqual(maps["sea"], {(D17.isoformat(), "奥只見ダム")})          # 一覧の地点で印が付いたもの(49.9 は付かない)
        self.assertIn(rm.SEA_LEGEND, p)
        self.assertEqual(p.count(f'stroke="{rm.SEA_RING}" stroke-width="2"/><circle r="{rm.PIN_R}"'), 1 + 1)   # ピン 1 つ + 凡例
        self.assertIn(f'<circle r="{rm.OTHER_R + 3}" fill="none" stroke="{rm.SEA_RING}"', p)               # ほかの主な地点(尾瀬)にも輪
        self.assertIn(rm.SEA_SENTENCE.format(v=85.0), p)
        self.assertIn("雲海の上に出る見込みです(地点より下の雲 85 %)。地図の雲の色は地上から見上げた雲なので、この地点には当てはまりません。", p)
        self.assertNotIn("地点より下の雲 50 %", p)

    def test_no_sea_values_no_mark(self):
        maps = self.build(None)
        self.assertNotIn(rm.SEA_LEGEND, maps["all"])
        self.assertNotIn(rm.SEA_RING, maps["all"])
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
            # 2026-12-11(1 枚の地図): 硬派コースのカードの番号だけが気軽コースの続き(1・2 → 4・5)。番号を除けば同じ
            renum = lambda t: re.sub(r'"rank": [45]', lambda m: '"rank": ' + str(int(m.group(0)[-1]) - 3), re.sub(r"(?m)^([45])\. ", lambda m: f"{int(m.group(1)) - 3}. ", t))  # noqa: E731
            self.assertEqual(outs[0], tuple([outs[1][0]] + [renum(x) for x in outs[1][1:]]))
            self.assertIsNotNone(weeks[0][1])
            no_rank = lambda h: re.sub(r'<td>\d+</td><td><a href', "<td></td><td><a href", re.sub(r'<div class="rank">\d+</div>', "", h))  # noqa: E731
            weeks = [(c, no_rank(h)) for c, h in weeks]
            # 2026-12-11: 星空レーダーつきのレポートからは、週末ページに星空レーダーの節が足される(利用者の決定 2026-12-10)。その節のほかは同じ
            self.assertIn('<section class="wk-radar">', weeks[1][1])
            self.assertEqual(weeks[0], (weeks[1][0], re.sub(r'\n<section class="wk-radar">.*?</section>', "", weeks[1][1], flags=re.S)))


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
                                      base.msm_nights(), True)
        real = self.page(maps)
        # 2026-12-11(feature/radar-one-map): 1 枚の地図を気軽コースの枠に置く。硬派コースは枠なし
        self.assertEqual(real.count(f'<div class="tier2-layout {rm.WIDE_LAYOUT_CLASS}">'), 1)
        self.assertEqual(real.count(f'<div class="map-panel {rm.WIDE_PANEL_CLASS}">'), 1)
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


class SummaryLineAtLimit(unittest.TestCase):
    """2026-12-10(利用者の決定): 上限で止められて説明の文を変えたとき(limit_text があるとき)は、画面の 1 行の後ろに
    かっこの中身(「MSM」など)を付けない。ほかの場合の 1 行は変えない。"""
    FR, ERR = LimitText.FR, LimitText.ERR
    run_best, msm_stops_after, ecm_stops_after, two_rows = (LimitText.run_best, LimitText.msm_stops_after,
                                                           LimitText.ecm_stops_after, LimitText.two_rows)

    def test_msm_stopped_line_does_not_end_with_msm(self):
        cloud = self.run_best(lambda la, lo: self.fail("ECMWF を取りに行った"), self.msm_stops_after(self.two_rows(), [10] * 8))
        self.assertTrue(cloud["limit_text"])
        line = rm.summary_line(cloud)
        self.assertTrue(line.endswith("途中でやめました(ECMWF は取りに行きません): 429 daily"), line)

    def test_ecmwf_stopped_line_does_not_end_with_source(self):
        msm = series(night_hours([None, 30, 30, 30, 30, 30, 30, 30]))
        for ok, src in ((5, rm.CLOUD_SRC_CUT_SOME), (0, rm.CLOUD_SRC_CUT_MSM)):
            cloud = self.run_best(self.ecm_stops_after(ok), lambda la, lo: msm)
            self.assertEqual(cloud["source_text"], src)
            line = rm.summary_line(cloud)
            self.assertTrue(line.endswith("ECMWF は途中でやめました(残りは MSM だけ): 429 daily"), line)

    def test_other_cases_keep_the_line(self):
        # ふだん(後ろに何も付けない)・MSM が 1 点も取れない(429 ではない)・一部の点だけ ECMWF → 今までどおり後ろに付ける
        h = series(night_hours([20] * 8))
        a = (35.5, 138.5)
        cases = [
            (lambda la, lo: h, lambda la, lo: h, None),
            (lambda la, lo: h, lambda la, lo: None, rm.CLOUD_SRC_ECMWF_ONLY),
            (lambda la, lo: h, lambda la, lo: None if (la, lo) == a else h, rm.CLOUD_SRC_PARTIAL),
        ]
        for get_ecm, get_msm, src in cases:
            line = rm.summary_line(self.run_best(get_ecm, get_msm))
            if src is None:
                self.assertTrue(line.endswith("秒)"), line)
            else:
                self.assertTrue(line.endswith(f" / {src}"), line)


class LimitTextWithoutHatch(unittest.TestCase):
    """2026-12-10(利用者の決定): 上限で止められても、その地図に出す夜のどれにも斜線のマスが無いときは、
    「斜線のマスは…」を言わず「予報の取得が利用の上限で途中で止まりました。」だけにする。MSM だけで計算した文は続ける。
    斜線のマスがあるとき・上限で止められていないときの文は変えない。"""
    ERR = LimitText.ERR
    BEST = rm.CLOUD_TEXT_BEST.format(h=3, src=rm.CLOUD_SRC_CUT_MSM)

    def test_cloud_text(self):
        cloud = {"best_hours": 3, "source_text": rm.CLOUD_SRC_CUT_MSM}
        for limit, without in ((rm.CLOUD_CUT, rm.CLOUD_CUT_NO_HATCH),
                               (rm.CLOUD_CUT + rm.CLOUD_CUT_MSM_ONLY, rm.CLOUD_CUT_NO_HATCH + rm.CLOUD_CUT_MSM_ONLY)):
            c = dict(cloud, limit_text=limit)
            self.assertEqual(rm._cloud_text(c), self.BEST + limit)                 # 斜線のマスがある(今までどおり)
            self.assertEqual(rm._cloud_text(c, True), self.BEST + limit)
            self.assertEqual(rm._cloud_text(c, False), self.BEST + without)
            self.assertNotIn("斜線", rm._cloud_text(c, False))
        for src in (rm.CLOUD_SRC_BEST, rm.CLOUD_SRC_ECMWF_ONLY, rm.CLOUD_SRC_PARTIAL):     # 上限で止められていない → 変えない
            c = {"best_hours": 3, "source_text": src, "limit_text": ""}
            self.assertEqual(rm._cloud_text(c, False), rm._cloud_text(c, True))

    def test_map_without_hatch(self):
        # どの点も MSM に 1 時刻ずつ欠け(全部の点で ECMWF が要る)、ECMWF は 1 点目で 429。MSM のある時刻だけで全部のマスに値が出る
        gaps = {"2026-10-17T22:00", "2026-10-18T23:00"}
        err = self.ERR

        class Cache(base.FakeCache):
            def get_hourly(self, lat, lon, model, forecast_days, variables):
                self.calls.append((lat, lon, model))
                if model == gr.ECMWF_MODEL:
                    raise err
                self.call_count += 1
                h = base.hourly_for({D17: 45.0, D18: 80.0})
                h["cloud_cover"] = [None if t in gaps else v for t, v in zip(h["time"], h["cloud_cover"])]
                return h
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps = gr.build_real_maps(Cache(), fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True)
        self.assertIn("ECMWF は途中でやめました(残りは MSM だけ)", out.getvalue())
        for gid in ("all",):          # 2026-12-11(feature/radar-one-map): 気軽・硬派の 2 枚 → 1 枚
            html = maps[gid]
            self.assertIn(rm.CLOUD_CUT_NO_HATCH + rm.CLOUD_CUT_MSM_ONLY, html)
            self.assertNotIn(rm.CLOUD_CUT, html)
            self.assertNotIn(rm.CLOUD_PARTIAL, html)
            self.assertNotIn(rm.CLOUD_NIGHT_NONE, html)

    def test_map_with_hatch_keeps_the_text(self):
        # MSM の途中で 429 → 斜線のマスがある → 今までの文のまま
        cache = base.FakeCache(fail_after=60, error=self.ERR)
        with contextlib.redirect_stdout(io.StringIO()):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, list(fx.CASUAL) + list(fx.HARDCORE) + base.OTHERS,
                                      base.msm_nights(), True)
        self.assertIn(self.BEST + rm.CLOUD_CUT, maps["all"])
        self.assertNotIn(rm.CLOUD_CUT_NO_HATCH, maps["all"])


if __name__ == "__main__":
    unittest.main()
