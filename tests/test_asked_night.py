"""scripts/asked_night.py(1つの夜を聞かれたときの、保存の使い方と候補に無い理由の1文)のテスト。2026-11-29 追加。
通信しない・計算しない。JSON はテストの中で小さく作る。"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import asked_night as an  # noqa: E402

JST = timezone(timedelta(hours=9))
MADE = datetime(2026, 11, 28, 9, 50, tzinfo=JST)
SOON = MADE + timedelta(hours=1)


def scanned(day, selected=False, reason="not_in_top_n", regime=None):
    return {"night_date": day, "selected": selected, "regime": regime if selected else None,
            "not_selected_reason": None if selected else reason}


def requested(day, kind="moon_free", none_reason=None, selected=False, reason="not_in_top_n", forecast="ECMWF"):
    return {"night_date": day, "selected": selected, "regime": "ECMWF" if selected else None,
            "not_selected_reason": None if selected else reason, "window_kind": kind, "none_reason": none_reason,
            "forecast_regime": forecast}


def data(**kw):
    d = {"schema": "hoshibiyori-explore/1", "generated_at": MADE.isoformat(),
         "thresholds": {"num_candidate_nights": 6, "num_nights_to_scan": 14},
         "scanned_nights": [scanned("2026-11-29"), scanned("2026-12-05", True, regime="ECMWF"),
                            scanned("2026-12-01", reason="no_moon_free_window"),
                            scanned("2026-12-02", reason="no_astronomical_darkness")],
         "nights": [{"night_date": "2026-12-05"}],
         "finals": [], "outlooks": [{"night_date": "2026-12-05"}]}
    d.update(kw)
    return d


class AssessTests(unittest.TestCase):
    def test_not_in_top_and_not_requested(self):
        self.assertEqual(an.assess(data(), date(2026, 11, 29), SOON),
                         (an.NEED_EXPLORE, "今朝の探索では、11/29 の夜は月の条件で上位6夜に入らず、雲を調べていません。"))

    def test_requested_is_read_before_scanned(self):
        # 上位の夜に入らなくても、聞かれた夜として雲を調べてあれば「調べていません」とは言わない
        d = data(requested_nights=[requested("2026-11-29")])
        verdict, text = an.assess(d, date(2026, 11, 29), SOON)
        self.assertEqual(verdict, an.USE)
        self.assertEqual(text, "11/29 の夜は月の条件で上位6夜に入っていませんが、聞かれた夜として雲を調べてあります。")
        self.assertNotIn("調べていません", text)

    def test_selected_night_needs_no_reason(self):
        self.assertEqual(an.assess(data(), date(2026, 12, 5), SOON), (an.USE, None))

    def test_selected_night_without_candidates(self):
        self.assertEqual(an.assess(data(outlooks=[]), date(2026, 12, 5), SOON),
                         (an.USE, "今朝の探索では、12/5 の夜は候補の夜でしたが、条件を通った地点はありませんでした。"))

    def test_selected_but_outside_forecast(self):
        d = data(requested_nights=[requested("2026-12-05", kind="none", none_reason="out_of_forecast_range", selected=True,
                                             forecast=None)])
        self.assertEqual(an.assess(d, date(2026, 12, 5), SOON),
                         (an.CANNOT, "今朝の探索では、12/5 の夜は雲の予報の範囲の外のため、雲を調べていません。"))

    def test_out_of_scanned_range_uses_the_count_from_the_json(self):
        d = data(requested_nights=[requested("2026-12-20", kind="none", none_reason="out_of_scanned_range", forecast=None)])
        self.assertEqual(an.assess(d, date(2026, 12, 20), SOON)[1],
                         "今朝の探索では、12/20 の夜は探索する14夜の外のため、雲を調べていません。")

    def test_other_scanned_reasons(self):
        self.assertEqual(an.assess(data(), date(2026, 12, 1), SOON),
                         (an.NEED_EXPLORE, "今朝の探索では、12/1 の夜は月の無い暗い時間帯が無いため候補の夜に入らず、雲を調べていません。"))
        self.assertEqual(an.assess(data(), date(2026, 12, 2), SOON)[0], an.CANNOT)

    def test_missing_night_has_no_invented_reason(self):
        self.assertEqual(an.assess(data(), date(2026, 12, 20), SOON),
                         (an.NEED_EXPLORE, "今朝の探索は 12/20 の夜を調べていません。"))

    def test_json_without_scanned_nights(self):
        d = data()
        del d["scanned_nights"]
        self.assertEqual(an.assess(d, date(2026, 11, 29), SOON),
                         (an.NEED_EXPLORE, "今朝の探索は 11/29 の夜を調べていません。"))

    def test_top_count_missing_gives_no_reason(self):
        d = data(thresholds={})
        self.assertEqual(an.assess(d, date(2026, 11, 29), SOON)[1], "今朝の探索は 11/29 の夜を調べていません。")

    def test_no_saved_json(self):
        self.assertEqual(an.assess(None, date(2026, 11, 29), SOON), (an.NEED_EXPLORE, None))


class FreshnessTests(unittest.TestCase):
    """期限は雲量の保存の期限(MSM 3時間 / ECMWF 6時間)。11/28 の夜の 09:50 の保存は、23:00 には使えない。"""

    def test_ecmwf_six_hours(self):
        d = data()
        self.assertTrue(an.is_fresh(d, date(2026, 12, 5), MADE + timedelta(hours=6)))
        self.assertFalse(an.is_fresh(d, date(2026, 12, 5), MADE + timedelta(hours=6, minutes=1)))
        self.assertEqual(an.assess(d, date(2026, 12, 5), MADE.replace(hour=23))[0], an.NEED_EXPLORE)

    def test_msm_three_hours(self):
        d = data(requested_nights=[requested("2026-11-28", forecast="MSM")])
        self.assertTrue(an.is_fresh(d, date(2026, 11, 28), MADE + timedelta(hours=3)))
        self.assertFalse(an.is_fresh(d, date(2026, 11, 28), MADE + timedelta(hours=3, minutes=1)))

    def test_unknown_regime_uses_the_shorter(self):
        self.assertFalse(an.is_fresh(data(), date(2026, 12, 20), MADE + timedelta(hours=4)))

    def test_stale_permanent_reason_asks_for_a_new_run(self):
        d = data(requested_nights=[requested("2026-12-20", kind="none", none_reason="out_of_scanned_range", forecast=None)])
        self.assertEqual(an.assess(d, date(2026, 12, 20), MADE + timedelta(days=2))[0], an.NEED_EXPLORE)

    def test_bad_time_is_not_fresh(self):
        for value in (None, "x", "2026-11-28T09:50:00"):
            self.assertFalse(an.is_fresh(data(generated_at=value), date(2026, 12, 5), SOON), value)


class LabelTests(unittest.TestCase):
    def test_labels(self):
        d = data()
        self.assertEqual(an.run_label(d, MADE + timedelta(hours=1)), "今朝の探索")
        self.assertEqual(an.run_label(data(generated_at=MADE.replace(hour=13).isoformat()), MADE.replace(hour=20)), "今日の探索")
        self.assertEqual(an.run_label(d, MADE + timedelta(days=1)), "昨日の探索")
        self.assertEqual(an.run_label(d, MADE + timedelta(days=3)), "11/28 の探索")
        self.assertEqual(an.run_label(data(generated_at=None), MADE), "保存した探索")


class CommandTests(unittest.TestCase):
    def run_main(self, argv, now=SOON):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = an.main(argv, now=now)
        return code, out.getvalue().splitlines()

    def test_output_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "explore_stars.json"
            path.write_text(json.dumps(data(), ensure_ascii=False), encoding="utf-8")
            self.assertEqual(self.run_main(["--night", "2026-12-05", "--json", str(path)]),
                             (0, ["判定: 使える", "理由: なし", f"保存先: {path.resolve()}"]))
            code, lines = self.run_main(["--night", "2026-11-29", "--json", str(path)])
            self.assertEqual(code, 3)
            self.assertEqual(lines[1], "理由: 今朝の探索では、11/29 の夜は月の条件で上位6夜に入らず、雲を調べていません。")
            self.assertEqual(self.run_main(["--night", "2026-12-02", "--json", str(path)])[0], 4)
            none = Path(tmp) / "none.json"
            self.assertEqual(self.run_main(["--night", "2026-11-29", "--json", str(none)]),
                             (3, ["判定: 探索が要る", "理由: なし", f"保存先: {none.resolve()}"]))

    def test_not_an_explore_json_is_treated_as_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            path.write_text(json.dumps({"schema": "other/1"}), encoding="utf-8")
            self.assertIsNone(an.load(path))

    def test_default_path_is_in_the_data_area(self):
        self.assertEqual(an.DEFAULT_JSON.format(target="stars"), "out/explore_stars.json")


if __name__ == "__main__":
    unittest.main()
