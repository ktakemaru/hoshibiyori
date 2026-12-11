"""1 つの夜を聞かれたときの星空レーダー(scripts/asked_night.py --map-html。2026-12-12。通信しない)。

- ピンは聞かれた夜の結果(requested_nights の通った地点)を night_rank の順に 1, 2, …(答えの一覧の順と同じ)。
- MSM の範囲の外の夜は ECMWF で塗られ、「先の予報」の 1 行が出る。0 件の夜も地図を出す。
- --map-html を付けないときの画面は今までと同じ。判定が「使える」でなければ地図を書かない。
"""
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import asked_night as an  # noqa: E402
import asked_night_map as anm  # noqa: E402
import generate_report as gr  # noqa: E402
import report_map as rm  # noqa: E402

JST = timezone(timedelta(hours=9))
NIGHT = date(2026, 12, 12)


class FakeCache:
    """MSM は 12/13 12 時まで、ECMWF は 12/22 まで。値はモデルごとに一定。"""

    def __init__(self):
        self.call_count, self.models = 0, []

    def get_hourly(self, lat, lon, model, forecast_days, variables):
        self.call_count += 1
        self.models.append(model)
        end = datetime(2026, 12, 13, 12) if model == gr.MSM_MODEL else datetime(2026, 12, 22)
        t, times, vals = datetime(2026, 12, 12, 0), [], []
        while t < end:
            times.append(t.isoformat(timespec="minutes"))
            vals.append(20.0 if model == gr.MSM_MODEL else 70.0)
            t += timedelta(hours=1)
        return {"time": times, "cloud_cover": vals}


def site(k, status="passed", rank=None, lat=36.0, lon=139.0):
    return {"site_id": f"s{k}", "site_name": f"地点{k}", "municipality": "某町", "status": status, "night_rank": rank,
            "clear_start": "2026-12-12T21:00:00+09:00", "clear_end": "2026-12-13T02:00:00+09:00", "clear_hours": 5.0,
            "mean_obstruction": 8.0, "alr": 1.5, "alr_rank_pct": 20.0}


def data(night=NIGHT, regime="MSM", sites=None, generated="2026-12-12T00:10:00+09:00"):
    sites = sites if sites is not None else [site(1, rank=2, lat=36.5), site(2, rank=1), site(3, status="failed"), site(4, rank=3)]
    index = [{"site_id": s["site_id"], "name": s["site_name"], "municipality": "某町", "lat": 36.0 + int(s["site_id"][1:]) * 0.1,
              "lon": 139.0} for s in sites]
    return {"schema": "hoshibiyori-explore/1", "generated_at": generated, "site_index": index, "finals": [], "outlooks": [],
            "scanned_nights": [{"night_date": night.isoformat(), "selected": True, "regime": regime}],
            "requested_nights": [{"night_date": night.isoformat(), "scanned": True, "forecast_regime": regime, "selected": True,
                                  "window_kind": "moon_free",
                                  "window_start": f"{night.isoformat()}T21:00:00+09:00",
                                  "window_end": (night + timedelta(days=1)).isoformat() + "T04:00:00+09:00", "sites": sites}]}


def map_data(page):
    m = re.search(r'<script type="application/json" class="hmap-data">(.*?)</script>', page, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class Page(unittest.TestCase):
    def test_pins_follow_the_night_rank(self):
        page, line = anm.render_page(data(), NIGHT, FakeCache())
        d = map_data(page)
        pins = [(p["n"], p["nm"]) for p in d["n"][0]["s"] if p["t"] == 1]
        self.assertEqual(sorted(pins), [(1, "地点2"), (2, "地点1"), (3, "地点4")])      # failed の地点3 は出さない
        self.assertIn("星空レーダーの雲", line)
        self.assertNotIn("hmap-fn", page)                                         # 3 晩先までの夜は 1 行なし

    def test_far_night_has_the_far_note_and_ecmwf(self):
        cache = FakeCache()
        page, _ = anm.render_page(data(night=date(2026, 12, 19), regime="ECMWF"), date(2026, 12, 19), cache)
        d = map_data(page)
        self.assertEqual(d["n"][0]["fnote"], rm.FAR_NOTE)
        self.assertIn(gr.ECMWF_MODEL, cache.models)

    def test_no_passed_site_still_draws_the_map(self):
        page, _ = anm.render_page(data(sites=[site(1, status="failed")]), NIGHT, FakeCache())
        self.assertIn(rm.NIGHT_EMPTY, map_data(page)["n"][0]["cnt"])

    def test_night_not_in_the_json(self):
        page, line = anm.render_page(data(), date(2026, 12, 25), FakeCache())
        self.assertIsNone(page)
        self.assertIn("作っていません", line)

    def test_top_n_pins_and_the_rest_as_others(self):
        many = [site(k, rank=k) for k in range(1, 14)]
        page, _ = anm.render_page(data(sites=many), NIGHT, FakeCache())
        ss = map_data(page)["n"][0]["s"]
        self.assertEqual(sorted(p["n"] for p in ss if p["t"] == 1), list(range(1, anm.TOP_N + 1)))
        self.assertEqual(sum(1 for p in ss if p["t"] == 2), 3)

    def test_finals_fallback_uses_the_rank_order(self):
        dd = data()
        dd["requested_nights"] = []
        dd["finals"] = [{"night_date": "2026-12-12", "site_name": n, "municipality": "町", "site_lat": 36.2, "site_lon": 139.1 + r / 10,
                         "window_start": "2026-12-12T21:00:00+09:00", "window_end": "2026-12-13T02:00:00+09:00",
                         "clear_hours": 5.0, "mean_obstruction": 3.0, "alr": 1.0, "alr_rank_pct": 9.0, "rank": r}
                        for n, r in (("B", 7), ("A", 2))]
        dd["finals"].append(dict(dd["finals"][0], site_name="参考", rank=1, is_primary=False))   # 参考の地点は使わない
        dd["scanned_nights"][0].update(window_start="2026-12-12T21:00:00+09:00", window_end="2026-12-13T04:00:00+09:00")
        page, _ = anm.render_page(dd, NIGHT, FakeCache())
        self.assertEqual(sorted((p["n"], p["nm"]) for p in map_data(page)["n"][0]["s"] if p["t"] == 1), [(1, "A"), (2, "B")])

    def test_tokyo_is_the_same_as_the_report(self):
        self.assertEqual((anm.TOKYO_LAT, anm.TOKYO_LON), (gr.TOKYO_LAT, gr.TOKYO_LON))


class LatCache(FakeCache):
    """ECMWF の雲は格子点の緯度で決まる(36.75 以上 90・36.25〜36.75 は 45・それより南 10)。2026-12-12 朝。
    マスの値は四隅の平均: 地点1・2 のマス 27.5(少ない)、地点3・4 は 45(半分ほど)、地点5〜8 は 67.5 か 90(多い)。"""

    def get_hourly(self, lat, lon, model, forecast_days, variables):
        h = super().get_hourly(lat, lon, model, forecast_days, variables)
        if model == gr.MSM_MODEL:
            return h
        v = 90.0 if lat >= 36.75 else 45.0 if lat >= 36.25 else 10.0
        return dict(h, cloud_cover=[v] * len(h["cloud_cover"]))


class FarNightByCloud(unittest.TestCase):
    """先の夜を聞かれたときも、レポートと同じく雲で選ぶ(2026-12-12 朝)。地点 k の緯度は 36.0 + k × 0.1。"""
    FAR = date(2026, 12, 19)

    def pins(self, sites, cache):
        page, line = anm.render_page(data(night=self.FAR, regime="ECMWF", sites=sites), self.FAR, cache)
        ss = map_data(page)["n"][0]["s"]
        return sorted((p["n"], p["nm"]) for p in ss if p["t"] == 1), [p for p in ss if p["t"] == 2], line, ss

    def test_only_clear_sites_are_picked(self):
        # 2026-12-12 昼(利用者の決定 1): 「少ない」だけ。前は「半分ほど」の地点3・4 も後ろに続いた(番号 3・4)
        sites = [site(k, rank=k) for k in range(1, 9)]          # 地点1・2 は少ない、3・4 は半分ほど、5〜8 は多い
        pins, others, line, ss = self.pins(sites, LatCache())
        self.assertEqual(pins, [(1, "地点1"), (2, "地点2")])
        self.assertEqual(others, [])
        self.assertIn("先の夜の地点を選ぶ雲", line)
        info = {p["nm"]: p["i"] for p in ss}
        self.assertIn(rm.FAR_PICK_TEXT, info["地点1"])
        self.assertNotIn("地点3", info)
        page, _ = anm.render_page(data(night=self.FAR, regime="ECMWF", sites=sites), self.FAR, LatCache())
        self.assertIn(anm.FAR_LEAD, page)                       # 答えの一覧も地図の番号の順で書くことを言う
        self.assertNotIn("答えの一覧の順位とは違います", page)
        self.assertNotIn(anm.LEAD_NUMBERS, page)

    def test_half_only_far_night_is_empty(self):
        # 「少ない」が無い夜は、「半分ほど」のマスに地点があっても 0 件
        sites = [site(k, rank=k - 2) for k in (3, 4)]
        pins, others, _, _ = self.pins(sites, LatCache())
        self.assertEqual((pins, others), ([], []))
        order = {}
        page, _ = anm.render_page(data(night=self.FAR, regime="ECMWF", sites=sites), self.FAR, LatCache(), order=order)
        self.assertIn(rm.NIGHT_EMPTY, map_data(page)["n"][0]["cnt"])
        self.assertEqual(order, {"names": []})
        self.assertIn(anm.FAR_LEAD, page)

    def test_answer_order_is_the_map_numbers(self):
        # 2026-12-12 昼(利用者の決定 2): 答えの一覧は地図の番号と同じ地点・同じ順。night_rank と違う並びでも地図の番号の順
        sites = [site(5, rank=1), site(2, rank=2), site(3, rank=3), site(1, rank=4)]
        order = {}
        page, _ = anm.render_page(data(night=self.FAR, regime="ECMWF", sites=sites), self.FAR, LatCache(), order=order)
        pins = sorted((p["n"], p["nm"]) for p in map_data(page)["n"][0]["s"] if p["t"] == 1)
        self.assertEqual(pins, [(1, "地点2"), (2, "地点1")])
        self.assertEqual(order["names"], [nm for _, nm in pins])
        self.assertEqual(an.order_line(order["names"]), "答えの一覧の順(地図の番号): 1 地点2 / 2 地点1")
        self.assertEqual(an.order_line([]), an.ORDER_EMPTY)

    def test_write_map_prints_the_order_only_for_far_nights(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "e.json"
            out = Path(tmp) / "m.html"
            p.write_text(json.dumps(data(night=self.FAR, regime="ECMWF", sites=[site(k, rank=k) for k in range(1, 9)]),
                                    ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                an.write_map(self.FAR, an.USE, p, out, cache=LatCache())
            lines = buf.getvalue().splitlines()
            self.assertTrue(lines[0].startswith("地図: "))
            self.assertEqual(lines[1:], ["答えの一覧の順(地図の番号): 1 地点1 / 2 地点2"])
            p.write_text(json.dumps(data(sites=[site(k, rank=k) for k in range(1, 9)]), ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                an.write_map(NIGHT, an.USE, p, out, cache=LatCache())
            self.assertEqual(len(buf.getvalue().splitlines()), 1)        # 3 晩先までの夜は今までと同じ(地図の 1 行だけ)

    def test_all_cloud_far_night_is_empty_with_a_map(self):
        page, _ = anm.render_page(data(night=self.FAR, regime="ECMWF", sites=[site(k, rank=k) for k in range(5, 9)]),
                                  self.FAR, LatCache())
        self.assertIn(rm.NIGHT_EMPTY, map_data(page)["n"][0]["cnt"])
        self.assertIn('<g class="hmap-cw">', page)

    def test_msm_night_is_not_filtered(self):
        sites = [site(k, rank=k) for k in range(1, 9)]
        page, line = anm.render_page(data(sites=sites), NIGHT, LatCache())
        self.assertEqual(len([p for p in map_data(page)["n"][0]["s"] if p["t"] == 1]), 8)
        self.assertNotIn("先の夜の地点を選ぶ雲", line)
        self.assertIn(anm.LEAD_NUMBERS, page)
        order = {}
        anm.render_page(data(sites=sites), NIGHT, LatCache(), order=order)
        self.assertEqual(order, {})                                      # 3 晩先までの夜は night_rank の順のまま


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.json = self.dir / "e.json"
        self.json.write_text(json.dumps(data(), ensure_ascii=False), encoding="utf-8")
        self.now = datetime(2026, 12, 12, 0, 30, tzinfo=JST)

    def run_main(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = an.main(["--night", "2026-12-12", "--target", "stars", "--json", str(self.json), *extra], now=self.now)
        return code, out.getvalue()

    def test_without_the_argument_the_output_is_unchanged(self):
        code, out = self.run_main()
        self.assertEqual(out.splitlines()[:2], ["判定: 使える", "理由: なし"])
        self.assertEqual(len(out.splitlines()), 3)

    def test_map_is_written_when_usable(self):
        target = self.dir / "m.html"
        orig = an.write_map
        an.write_map = lambda n, v, p, o, cache=None: orig(n, v, p, o, cache=FakeCache())
        try:
            code, out = self.run_main("--map-html", str(target))
        finally:
            an.write_map = orig
        self.assertEqual(code, 0)
        self.assertTrue(target.is_file())
        self.assertEqual(out.splitlines()[:3], self.run_main()[1].splitlines())
        self.assertTrue(out.splitlines()[3].startswith("地図: "))
        self.assertIn('<div class="hmap" id="hmap-night">', target.read_text(encoding="utf-8"))

    def test_no_map_when_the_saved_run_is_not_usable(self):
        target = self.dir / "m.html"
        self.now = datetime(2026, 12, 12, 9, 0, tzinfo=JST)               # MSM の保存の期限(3 時間)を過ぎた
        code, out = self.run_main("--map-html", str(target))
        self.assertFalse(target.exists())
        self.assertIn("地図: 作っていません", out)


if __name__ == "__main__":
    unittest.main()
