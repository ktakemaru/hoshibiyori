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


class FakeSky:
    """銀河中心の計算の代わり(見えるかどうかだけを返す)。"""
    made = 0

    def __init__(self, visible):
        self._visible = visible
        FakeSky.made += 1

    def visible(self, night):
        return self._visible

    def next_sentence(self, night):
        return "次に見えるのは 2027/1/17 の夜から。"


def site(status):
    return {"site_id": "x", "status": status}


class PlanTests(unittest.TestCase):
    """--plan(どのモードで調べるか・次にすること・予告の1行)。2026-11-29 追加。"""

    def plan(self, tmp, visible=True, target=None, want=False, milkyway=None, stars=None, now=SOON):
        calls = []
        an_root = an.DATA_ROOT
        try:
            an.DATA_ROOT = Path(tmp)
            (Path(tmp) / "out").mkdir(exist_ok=True)
            for name, d in (("milkyway", milkyway), ("stars", stars)):
                if d is not None:
                    (Path(tmp) / "out" / f"explore_{name}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            lines = an.plan(date(2026, 11, 30), target, want, None, now, sky_factory=lambda: FakeSky(visible),
                            estimate=lambda t: calls.append(t) or {"stars": "約6分", "milkyway": "約10分"}[t],
                            count=lambda: 897)
        finally:
            an.DATA_ROOT = an_root
        return dict(line.split(": ", 1) for line in lines), calls

    def test_not_visible_uses_stars_from_the_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, calls = self.plan(tmp, visible=False)
        self.assertEqual(out["モード"], "stars(星空・星座モード)")
        self.assertEqual(out["天の川の中心"], "見えない")
        self.assertEqual(out["一文"], "今の時期は天の川の中心が見えないので、冬の星座や惑星で探しました。")
        self.assertEqual(out["次"], "探索する")
        self.assertEqual(out["予告"], "全897地点の雲を調べます。約6分かかります。")
        self.assertEqual(calls, ["stars"])           # 予告の時間は選んだモードの見積もり
        self.assertTrue(out["保存先"].endswith("explore_stars.json"))
        self.assertEqual(out["次に見える"], "なし")   # 天の川を撮りたいと言われていなければ出さない

    def test_visible_uses_milkyway_with_its_estimate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, calls = self.plan(tmp, visible=True)
        self.assertEqual(out["モード"], "milkyway(天の川モード)")
        self.assertEqual(out["一文"], "なし")
        self.assertEqual(out["予告"], "全897地点の雲を調べます。約10分かかります。")
        self.assertEqual(calls, ["milkyway"])

    def test_zero_passed_in_milkyway_switches_to_stars_without_asking(self):
        mw = data(requested_nights=[dict(requested("2026-11-30"), sites=[site("failed"), site("failed")])])
        with tempfile.TemporaryDirectory() as tmp:
            out, calls = self.plan(tmp, visible=True, milkyway=mw)
        self.assertEqual(out["モード"], "stars(星空・星座モード)")
        self.assertNotEqual(out["切り替え"], "なし")
        self.assertEqual(out["予告"], "星空・星座モードで調べ直します。約6分かかります。")
        self.assertEqual(calls, ["stars"])
        self.assertTrue(out["保存先"].endswith("explore_stars.json"))

    def test_after_the_stars_run_it_answers(self):
        mw = data(requested_nights=[dict(requested("2026-11-30"), sites=[site("failed")])])
        st = data(requested_nights=[dict(requested("2026-11-30"), sites=[site("passed"), site("failed")])])
        with tempfile.TemporaryDirectory() as tmp:
            out, calls = self.plan(tmp, visible=True, milkyway=mw, stars=st)
        self.assertEqual(out["次"], "答える")
        self.assertEqual(out["通った地点"], "1")
        self.assertEqual(out["予告"], "なし")
        self.assertEqual(calls, [])

    def test_explicit_stars_does_not_compute_the_galactic_center(self):
        FakeSky.made = 0
        with tempfile.TemporaryDirectory() as tmp:
            out, _calls = self.plan(tmp, target="stars")
        self.assertEqual(FakeSky.made, 0)
        self.assertEqual(out["天の川の中心"], "調べていない")
        self.assertEqual(out["一文"], "なし")

    def test_want_milkyway_says_when_it_is_next_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _calls = self.plan(tmp, visible=False, want=True)
        self.assertEqual(out["次に見える"], "次に見えるのは 2027/1/17 の夜から。")
        self.assertEqual(out["モード"], "stars(星空・星座モード)")

    def test_plan_always_exits_zero(self):
        # 終了コード 3 は道具の画面で「失敗」に見えた(2026-11-29 の会話)。--plan は「次:」の行で知らせる
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = an.main(["--night", "2026-11-30", "--plan", "--target", "stars", "--json", str(Path(tmp) / "none.json")],
                               now=SOON, estimate=lambda t: "約6分", count=lambda: 897)
        self.assertEqual(code, 0)
        self.assertIn("次: 探索する", out.getvalue().splitlines())

    def test_passed_count(self):
        d = data(requested_nights=[dict(requested("2026-11-30"), sites=[site("passed"), site("not_examined")])])
        self.assertEqual(an.passed_count(d, date(2026, 11, 30)), 1)
        self.assertEqual(an.passed_count(data(), date(2026, 12, 5)), 1)     # 候補の夜は finals/outlooks の数
        self.assertIsNone(an.passed_count(data(), date(2026, 11, 29)))
        self.assertIsNone(an.passed_count(None, date(2026, 11, 29)))


@unittest.skipUnless((an.DATA_ROOT / an.EPHEMERIS_REL).exists(), "天文暦が無い")
class SkyTests(unittest.TestCase):
    """暦を使う計算(通信しない)。2026-11-30 の夜は、実際の天の川モードの探索で全地点が方角か光害の条件で外れた夜。"""

    @classmethod
    def setUpClass(cls):
        cls.sky = an.Sky()

    def test_points_are_reference_and_edges(self):
        self.assertEqual([p["name"] for p in self.sky.points],
                         ["石廊崎", "八丈富士", "ドンデン高原", "三方五湖レインボーライン山頂公園", "マリンタワー"])

    def test_visibility(self):
        self.assertFalse(self.sky.visible(date(2026, 11, 30)))
        self.assertTrue(self.sky.visible(date(2026, 11, 10)))

    def test_next_range(self):
        first, end = self.sky.next_range(date(2026, 11, 30))
        self.assertEqual(first, date(2027, 1, 17))
        self.assertEqual(end, date(2027, 11, 21))
        self.assertFalse(self.sky.visible(first - timedelta(days=1)))
        self.assertFalse(self.sky.visible(end + timedelta(days=1)))
        self.assertIn("次に見えるのは 2027/1/17 の夜(明け方の", self.sky.next_sentence(date(2026, 11, 30)))


class EstimateTests(unittest.TestCase):
    def test_same_time_as_estimate_command(self):
        """予告の時間は `explore_hoshibiyori.py --estimate --target <モード>` の4行目の最初の「約○分」と同じ(通信しない)。"""
        ex = an._explore()
        for target in ("milkyway", "stars"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                ex.print_estimate("explore", target, ex.load_candidate_sites(), ex.DEFAULT_ASTRO_GRID)
            line = out.getvalue().splitlines()[3]
            got = an.estimate_time(target)
            if got is None:
                self.assertIn("まだ測っていません", line)
            else:
                self.assertTrue(line.startswith(f"時間の目安: {got}"), (line, got))


if __name__ == "__main__":
    unittest.main()
