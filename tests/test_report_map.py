"""レポートの地図「星空レーダー」(generate_report.py --map real、report_map.py)のテスト(通信しない)。

- --map を付けない・--map schema の出力は、今までの模式図のまま(変更前と同じ)。
- real: ピンの数と番号が一覧と合う、夜のボタン、だめだった時の代わりの選び方(10 km 未満は外す)、雲のマス、
  report_courses.py・weekend_page.py が real の report.html を今までどおり読める。
"""
import contextlib
import json
import io
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import generate_report as gr  # noqa: E402
import report_courses as rc  # noqa: E402
import report_map as rm  # noqa: E402
import weekend_page as wp  # noqa: E402
import test_report_courses_stars as fx  # noqa: E402  合成データの候補(星空・星座モードのテストと同じもの)
from biyori_map import base as B  # noqa: E402

JST = timezone(timedelta(hours=9))
D17, D18 = fx.D17, fx.D18
# その夜に条件を通った、一覧に無い主な地点(代わりの候補・ほかの主な地点)
OTHERS = [fx.card("奥只見ダムの近く", "魚沼市", 37.23, 139.33, clear_hours=3.0),   # 奥只見ダムから約 4 km(10 km 未満)
          fx.card("尾瀬", "片品村", 36.93, 139.24, clear_hours=4.0),
          fx.card("会津駒ヶ岳", "檜枝岐村", 37.05, 139.35, clear_hours=6.5)]
WINDOWS = {D17: (datetime(2026, 10, 17, 21, 0, tzinfo=JST), datetime(2026, 10, 18, 4, 0, tzinfo=JST)),
           D18: (datetime(2026, 10, 18, 22, 0, tzinfo=JST), datetime(2026, 10, 19, 4, 0, tzinfo=JST))}


def msm_nights():
    return [SimpleNamespace(night_date=d, window_start=w[0], window_end=w[1]) for d, w in WINDOWS.items()]


def hourly_for(value_by_night, start=datetime(2026, 10, 17, 0, 0), hours=72):
    """1 つの格子点の 1 時間ごとの cloud_cover(夜ごとに同じ値)。"""
    times, vals = [], []
    for k in range(hours):
        t = start + timedelta(hours=k)
        times.append(t.strftime("%Y-%m-%dT%H:%M"))
        night = D17 if t < datetime(2026, 10, 18, 12) else D18
        vals.append(value_by_night.get(night))
    return {"time": times, "cloud_cover": vals}


class FakeCache:
    """GridCloudCache の代わり(get_hourly の呼ばれ方を記録する)。"""

    def __init__(self, value=45.0, fail_after=None, error=None):
        self.calls, self.call_count, self.value, self.fail_after, self.error = [], 0, value, fail_after, error

    def get_hourly(self, lat, lon, model, forecast_days, variables):
        self.calls.append((lat, lon, model, forecast_days, variables))
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise self.error
        self.call_count += 1
        return hourly_for({D17: self.value, D18: 80.0})


def build(map_mode="real", cache=None, casual=fx.CASUAL, hardcore=fx.HARDCORE, others=OTHERS):
    real = None
    if map_mode == "real":
        with contextlib.redirect_stdout(io.StringIO()):
            real = gr.build_real_maps(cache or FakeCache(), casual, hardcore, list(casual) + list(hardcore) + others, msm_nights(), True)
    nights = fx.moon_nights()
    icons = {n.night_date: "🌓" for n in nights}
    gen = datetime.strptime("2026-10-17 11:20", "%Y-%m-%d %H:%M")
    return gr.render_html(SimpleNamespace(name="天の川銀河中心"), gen, nights, icons, {}, 0, 3, casual, hardcore,
                          "首都圏は晴れ間が多い見込みです。", {}, [], {}, "概況", target_mode="stars", real_maps=real)


def panel(html_text, gid):
    m = re.search(rf'<div class="hmap" id="hmap-{gid}">.*?</script><script>', html_text, re.S)
    return m.group(0) if m else ""


class SchemaUnchanged(unittest.TestCase):
    def test_default_and_schema_are_the_old_schema_map(self):
        old = fx.build_html("stars")
        self.assertEqual(build(map_mode="schema"), old)
        self.assertIn('class="schema-map"', old)
        self.assertNotIn("hmap", old)
        self.assertNotIn(rm.NAME, old)

    def test_candidate_group_default_is_schema(self):
        a = gr.render_candidate_group(fx.CASUAL, "t", "n", "e", stars_mode=True)
        b = gr.render_candidate_group(fx.CASUAL, "t", "n", "e", stars_mode=True, map_panel=None)
        self.assertEqual(a, b)
        self.assertIn("緯度経度に基づく模式図", a)

    def test_argument_default(self):
        self.assertEqual(gr.parse_args([]).map, "schema")
        self.assertIsNone(gr.parse_args([]).out)
        self.assertEqual(gr.parse_args(["--map", "real", "--out", "x.html"]).map, "real")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            gr.parse_args(["--map", "other"])


class RealMap(unittest.TestCase):
    def setUp(self):
        self.html = build()

    def test_replaces_only_the_map_panel(self):
        self.assertNotIn('class="schema-map"', self.html)
        # 2026-12-11(feature/radar-one-map): 気軽・硬派の 2 枚 → 1 枚
        self.assertEqual(self.html.count('<div class="hmap" '), 1)
        self.assertIn(f"<title>{rm.NAME}</title>", self.html)
        self.assertIn(rm.TAGLINE, self.html)
        self.assertIn("雲は予報です(今の観測ではありません)。", self.html)
        # カードは番号のほかは変えない(模式図のレポートと、カードの部分が同じ)。硬派コースの番号は気軽コースの続き(4・5)
        cards = lambda h: re.findall(r'<div class="cand-card">.*?</div>\s*</div>\s*</div>', h, re.S)  # noqa: E731
        no_num = lambda xs: [re.sub(r'<div class="cand-rank">\d+</div>', "", x) for x in xs]  # noqa: E731
        self.assertEqual(no_num(cards(self.html)), no_num(cards(fx.build_html("stars"))))
        self.assertEqual(re.findall(r'<div class="cand-rank">(\d+)</div>', self.html), ["1", "2", "3", "4", "5"])
        self.assertIn("Googleマップで開く", self.html)

    def test_pins_match_the_list(self):
        p = panel(self.html, "all")
        first = re.search(r'<g data-n="0">(.*?)</g></g>', p, re.S) or re.search(r'<g data-n="0">(.*)', p, re.S)
        nums = re.findall(r'<g class="mk t1" data-k="\d+"[^>]*>.*?font-weight="700" fill="#F6C945">(\d+)</text>', p)
        # 気軽コースの一覧: 1 奥只見ダム(17日)・2 枝折峠(17日)・3 奥只見ダム(18日)。硬派コース: 4 白米千枚田・5 白木峰展望台(17日)。
        # 1 枚の地図に、夜ごとにピンがあり、番号はカードと同じ
        self.assertEqual(sorted(nums), ["1", "2", "3", "4", "5"])
        self.assertIsNotNone(first)

    def test_night_buttons_and_start_night(self):
        p = panel(self.html, "all")
        chips = re.findall(r'<button type="button" class="hmap-chip" data-night="(\d)" aria-pressed="(\w+)">(.*?)</button>', p)
        self.assertEqual([(c[0], c[1]) for c in chips], [("0", "true"), ("1", "false")])
        self.assertIn("10/17<small>(土)</small><span>4か所</span>", chips[0][2])     # 気軽 2・硬派 2
        self.assertIn("10/18<small>(日)</small><span>1か所</span>", chips[1][2])
        # 1 枚だけ(硬派コースの地図は無い)
        self.assertEqual(panel(self.html, "hardcore"), "")
        self.assertEqual(panel(self.html, "casual"), "")

    def test_alternatives_skip_sites_within_10km(self):
        listed = [gr._map_site(c, i) for i, c in enumerate(fx.CASUAL[:2], 1)]
        others = [gr._map_site(c) for c in OTHERS]
        fr = rm.frame_for(listed, {"lat": gr.TOKYO_LAT, "lon": gr.TOKYO_LON})
        ss = rm.night_sites(listed, others, fr, {"lat": gr.TOKYO_LAT, "lon": gr.TOKYO_LON})
        names = [s["nm"] for s in ss]
        dam = names.index("奥只見ダム")
        alt_names = [names[j] for j, _ in ss[dam]["a"]]
        self.assertNotIn("奥只見ダムの近く", alt_names)              # 約 4 km(10 km 未満)は外す
        self.assertEqual(len(alt_names), rm.ALT_COUNT)
        kms = [d for _, d in ss[dam]["a"]]
        self.assertEqual(kms, sorted(kms))                            # 近い順
        self.assertTrue(all(d >= rm.ALT_MIN_KM for d in kms))

    def test_same_input_same_output_and_no_external_files(self):
        self.assertEqual(build(), self.html)
        for gid in ("all",):
            p = panel(self.html, gid)
            self.assertTrue(p)
            self.assertNotRegex(p, r'\ssrc=')
            self.assertNotRegex(p, r'href="(?!#)')


class NightCloud(unittest.TestCase):
    def test_uses_the_same_cache_key_as_the_explore(self):
        cache = FakeCache()
        with contextlib.redirect_stdout(io.StringIO()):
            gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, [], msm_nights(), True)
        self.assertTrue(cache.calls)
        # 2026-12-09 夜(利用者の決定): 塗り方は MSM 優先の 1 つだけ。ECMWF・MSM とも、探索と同じモデル・日数・変数の並びで読む
        for lat, lon, model, days, variables in cache.calls:
            self.assertIn((model, days), {(gr.ECMWF_MODEL, gr.ECMWF_MAX_FORECAST_DAYS), (gr.MSM_MODEL, gr.MSM_MAX_FORECAST_DAYS)})
            self.assertEqual(variables, gr.level_hourly_vars())
            self.assertAlmostEqual(lat / 0.25, round(lat / 0.25))     # 0.25 度の倍数の格子点。探索の格子セルと同じ点
            self.assertAlmostEqual(lon / 0.25, round(lon / 0.25))
        self.assertEqual(len(cache.calls), len({(c[0], c[1], c[2]) for c in cache.calls}))   # モデルごとに、同じ点を 2 回読まない

    def test_rate_limit_stops_and_report_still_renders(self):
        err = gr.OpenMeteoDailyLimitError("429 daily")
        cache = FakeCache(fail_after=60, error=err)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, [], msm_nights(), True)
        self.assertEqual(len(cache.calls), 61)                            # 61 回目で止まり、残りは取りに行かない
        self.assertIn("状態 partial", out.getvalue())
        self.assertIn("途中でやめました", out.getvalue())
        self.assertIn('class="hmap-cw"', maps["all"])                  # 取れた分だけを塗る
        self.assertIn(rm.CLOUD_PARTIAL, maps["all"])
        self.assertIn('fill="url(#hmap-all-hx)"', maps["all"])       # 取れなかったマスは斜線
        self.assertIn('<div class="hmap" id="hmap-all">', maps["all"])

    def test_no_cloud_values_gives_one_line(self):
        cache = FakeCache(fail_after=0, error=gr.OpenMeteoDailyLimitError("429 daily"))
        with contextlib.redirect_stdout(io.StringIO()):
            maps = gr.build_real_maps(cache, fx.CASUAL, fx.HARDCORE, [], msm_nights(), True)
        self.assertNotIn('class="hmap-cw"', maps["all"])
        self.assertIn(rm.CLOUD_NONE, maps["all"])


class ReadersStillWork(unittest.TestCase):
    """report_courses.py・weekend_page.py が real の report.html を今までどおり読める。"""

    def test_same_courses_as_schema(self):
        with tempfile.TemporaryDirectory() as d:
            outs = []
            for html_text in (fx.build_html("stars"), build()):
                p = Path(d) / "report_stars.html"
                p.write_text(html_text, encoding="utf-8")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = rc.main(["--report", str(p), "--json-out", str(Path(d) / "c.json")], now=fx.SAT)
                outs.append((code, out.getvalue(), (Path(d) / "c.json").read_text(encoding="utf-8")))
            self.assertEqual(outs[0][0], 0)
            # 2026-12-11(1 枚の地図): 硬派コースのカードの番号だけが気軽コースの続き(1・2 → 4・5)。ほかは同じ
            self.assertEqual(outs[0][0], outs[1][0])
            j0, j1 = (json.loads(o[2]) for o in outs)
            self.assertEqual([k["rank"] for k in j1["courses"][1]["candidates"]], [4, 5])
            for j in (j0, j1):
                j.pop("report_path", None)
                for k in j["courses"][1]["candidates"]:
                    k.pop("rank")
            self.assertEqual(j0, j1)
            self.assertEqual(re.sub(r"(?m)^[45]\. ", "#. ", outs[1][1]), re.sub(r"(?m)^[12]\. (白)", r"#. \1", outs[0][1]))

    def test_weekend_page_reads_real(self):
        with tempfile.TemporaryDirectory() as d:
            res = []
            for k, html_text in enumerate((fx.build_html("stars"), build())):
                p = Path(d) / f"report{k}.html"
                p.write_text(html_text, encoding="utf-8")
                out_html = Path(d) / f"w{k}.html"
                args = ["--report", str(p), "--access-notes", str(Path(d) / "no.json"), "--weather-commentary", str(Path(d) / "no2.json"),
                        "--spots", str(Path(d) / "no3.json"), "--out", str(out_html)]
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = wp.main(args, now=fx.SAT)
                res.append((code, out_html.read_text(encoding="utf-8") if out_html.exists() else None))
            self.assertEqual(res[0][0], res[1][0])
            self.assertIsNotNone(res[0][1])
            strip = lambda h: re.sub(r"report\d\.html", "report.html", h)  # noqa: E731
            # 2026-12-11: 星空レーダーつきのレポートからは、週末ページに星空レーダーの節が足される(利用者の決定 2026-12-10)。その節のほかは同じ
            self.assertIn('<section class="wk-radar">', res[1][1])
            no_radar = lambda h: re.sub(r'\n<section class="wk-radar">.*?</section>', "", h, flags=re.S)  # noqa: E731
            # 2026-12-11(1 枚の地図): 週末ページのカードの番号は、レポートの番号(地図のピンと同じ)。硬派コースは 4・5
            self.assertEqual(re.findall(r'<div class="rank">(\d+)</div>', res[1][1]), ["1", "2", "4", "5", "3"])
            no_rank = lambda h: re.sub(r'<td>\d+</td><td><a href', "<td></td><td><a href",  # noqa: E731
                                       re.sub(r'<div class="rank">\d+</div>', "", h))   # 一覧表の番号の列もレポートの番号
            self.assertEqual(strip(no_rank(res[0][1])), strip(no_rank(no_radar(res[1][1]))))


if __name__ == "__main__":
    unittest.main()
