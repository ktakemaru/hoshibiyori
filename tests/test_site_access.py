"""地点の行き方の区分(site_access.py。利用者の決定 2026-12-16)。通信しない。

- 登山が必要な地点は、ふだんの一覧・順位・件数から外れる。引数を付けたときだけ入り、「登山が必要」の文が付く。
- 区分の欄の無い地点は、今までどおり出る(外す地点が無いときの出力は、区分を見ない場合と同じ)。
"""
import contextlib
import functools
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "scripts", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import asked_night as an  # noqa: E402
import asked_night_map as anm  # noqa: E402
import explore_hoshibiyori as ex  # noqa: E402
import generate_report as gr  # noqa: E402
import report_courses as rc  # noqa: E402
import site_access as sa  # noqa: E402
import test_concierge_interface as tci  # noqa: E402
import weekend_page as wp  # noqa: E402
from test_explore_json import make_final, make_outlook  # noqa: E402

NOTE = "登山が必要(一般向けではありません)"


class RuleTests(unittest.TestCase):
    def test_listed(self):
        for access in (None, "car", "short_walk"):
            self.assertTrue(sa.is_listed(access))
        self.assertFalse(sa.is_listed("mountaineering"))
        self.assertTrue(sa.is_listed("mountaineering", True))
        for include in (False, True):
            self.assertFalse(sa.is_listed("excluded", include))

    def test_winter_months(self):
        got = {m for m in range(1, 13) if sa.winter_note("mountaineering", date(2027, m, 1))}
        self.assertEqual(got, {11, 12, 1, 2, 3, 4, 5})
        self.assertEqual(sa.winter_note("mountaineering", "2027-05-31"), sa.WINTER_NOTE)
        self.assertIsNone(sa.winter_note("mountaineering", "2027-06-01"))
        self.assertIsNone(sa.winter_note(None, "2027-01-01"))
        self.assertIsNone(sa.winter_note("mountaineering", None))

    def test_hidden_only_on_winter_nights(self):
        """冬は出さない印の地点は、11〜5 月の夜だけ、引数を付けても出さない。印の無い登山の地点(宝永山など)は今までどおり。"""
        top, other = {"access": "mountaineering", "hide_in_winter": True}, {"access": "mountaineering"}
        shown = lambda s, d, inc=True: sa.is_listed(sa.access_on(s, d), inc)     # noqa: E731
        self.assertEqual([shown(top, d) for d in ("2026-10-31", "2026-11-01", "2027-05-31", "2027-06-01")], [True, False, False, True])
        self.assertTrue(shown(other, date(2026, 12, 19)))
        for s in (top, other):
            for d in ("2026-08-01", "2026-12-19"):
                self.assertFalse(shown(s, d, False))
        self.assertIsNone(sa.access_on({}, "2026-12-19"))

    def test_unknown_value_is_refused(self):
        with self.assertRaises(ValueError):
            sa.check_access("mountain")

    def test_order_is_kept(self):
        items = [make_final("a"), make_final("b", access="mountaineering"), make_final("c")]
        self.assertEqual([x.site_name for x in sa.listed(items)], ["a", "c"])
        self.assertEqual([x.site_name for x in sa.listed(items, True)], ["a", "b", "c"])


class DataTests(unittest.TestCase):
    def test_named_site(self):
        sites = {s["name"]: s for s in ex.load_candidate_sites()}
        self.assertEqual(sites["剱沢キャンプ場"]["access"], "mountaineering")
        for name in ("乗鞍畳平", "美ヶ原高原", "石廊崎"):      # 車・バスで行ける高い所などは外さない(三方五湖レインボーライン山頂公園は 2027-01-02 に外す側へ。本人の決定)
            self.assertIsNone(sites[name]["access"], name)

    def test_mountaineering_sites(self):
        """登山が必要な地点は 19 か所(2026-12-16 の 6 と、利用者が決めた 2026-12-17 の 13)。"""
        sites = {s["id"]: s for s in json.loads(ex.STARGAZING_SPOTS_PATH.read_text(encoding="utf-8"))["spots"]
                 + json.loads(ex.STARGAZING_SPOTS_PATH.read_text(encoding="utf-8"))["viewpoint_reference"]}
        marked = {i for i, s in sites.items() if s.get("access") == "mountaineering"}
        added = {"curated_ext:009", "curated_ext:036", "viewpoint:1402646535", "viewpoint:1863871113", "viewpoint:2217829128",
                 "viewpoint:4456280289", "viewpoint:1525926868", "curated:031", "curated:052", "viewpoint:4678585175",
                 "viewpoint:12749537701", "viewpoint:2090550553", "viewpoint:10770488306"}
        self.assertEqual(len(marked), 19)
        self.assertLessEqual(added, marked)
        self.assertEqual({sites[i]["access_note"] for i in added}, {"本人の判断(2026-12-17)"})

    def test_only_the_summit_of_fuji_is_hidden_in_winter(self):
        """冬は出さないのは富士山頂だけ(利用者の決定 2026-12-17)。宝永山山頂と富士山五合目は冬も出す。"""
        sites = {s["id"]: s for s in ex.load_candidate_sites()}
        self.assertEqual([i for i, s in sites.items() if s["hide_in_winter"]], ["test:富士山頂"])
        night = date(2026, 12, 19)
        self.assertEqual([sa.access_on(sites[i], night) for i in ("test:富士山頂", "viewpoint:5566208331", "curated_ext:032")],
                         ["excluded", "mountaineering", None])

    def test_closed_roads_in_winter(self):
        """冬に道路・乗り物が止まる地点(利用者の決定 2026-12-17 夜 D17)。期間の両端の夜まで外し、登山の引数を付けても出さない。"""
        sites = {s["id"]: s for s in ex.load_candidate_sites()}
        want = {"curated:083": ("2026-10-31", "2026-11-01", "2027-05-14", "2027-05-15"),          # 乗鞍畳平
                "curated_ext:010": ("2026-11-15", "2026-11-16", "2027-04-16", "2027-04-17")}      # 上高地
        for i in ("curated:066", "curated:067", "curated:068"):                                   # 立山室堂平・弥陀ヶ原・ホテル立山
            want[i] = ("2026-11-30", "2026-12-01", "2027-04-14", "2027-04-15")
        want.update({"curated_ext:056": ("2026-11-23", "2026-11-24", "2027-04-08", "2027-04-09"),     # 乗鞍岳スカイライン(平湯峠)(2026-12-18。注意だけから外す側へ)
                     "curated_ext:014": ("2026-11-10", "2026-11-11", "2027-04-21", "2027-04-22"),     # 志賀高原(渋峠)
                     "viewpoint:8850245789": ("2026-11-10", "2026-11-11", "2027-04-21", "2027-04-22"),  # 草津白根山火口展望台
                     "curated:011": ("2026-11-24", "2026-11-25", "2027-04-21", "2027-04-22"),         # 野反湖
                     "curated_ext:008": ("2026-10-25", "2026-10-26", "2027-06-05", "2027-06-06")})    # 栂池自然園
        want.update({"curated:056": ("2026-11-18", "2026-11-19", "2027-04-15", "2027-04-16"),         # 白駒の池(2026-12-18 その3)
                     "curated:049": ("2026-11-17", "2026-11-18", "2027-04-20", "2027-04-21"),         # 美ヶ原高原
                     "curated:055": ("2026-11-17", "2026-11-18", "2027-04-20", "2027-04-21"),         # 美ヶ原自然保護センター
                     "curated_ext:003": ("2026-11-17", "2026-11-18", "2027-04-20", "2027-04-21"),     # 王ヶ頭
                     "curated_ext:054": ("2026-11-23", "2026-11-24", "2027-04-16", "2027-04-17"),     # 伊吹山ドライブウェイ
                     "curated_ext:037": ("2026-11-05", "2026-11-06", "2027-04-27", "2027-04-28"),     # 笹ヶ峰高原
                     "curated_ext:039": ("2026-11-03", "2026-11-04", "2027-06-30", "2027-07-01"),     # 枝折峠
                     "curated_ext:061": ("2026-11-12", "2026-11-13", "2027-05-31", "2027-06-01")})    # 有峰湖
        year_end = {"curated:030", "curated_ext:005"}      # 年末年始に休む施設(2026-12-27。test_site_data_20261227.py で見る)
        later = {"curated_ext:013", "curated_ext:015", "curated_ext:044", "curated_ext:060", "curated_ext:062",
                 "curated_ext:016", "curated_ext:033", "curated_ext:055"}     # 2027-01-02 に足した(test_site_notes_20270102.py で見る)
        later |= {"curated:047", "curated:061", "curated:063", "curated:064", "curated:065", "curated_ext:012", "curated_ext:040"}     # 2027-01-02 に足した(test_night_access_20270102.py で見る)
        self.assertEqual({i for i, s in sites.items() if s["closed_period"]} - year_end - later, set(want))
        for i, days in want.items():
            road = dict(sites[i], lodging_closed=None)     # 道路・乗り物の期間だけを見る(宿の休みは test_night_access_20270102.py で見る)
            got = [sa.is_listed(sa.access_on(road, d), inc) for inc in (False, True) for d in days]
            self.assertEqual(got, [True, False, False, True] * 2, i)
            self.assertFalse(sa.is_listed(sa.access_on(sites[i], date(2027, 1, 10))), i)
            p = sites[i]["closed_period"]
            self.assertTrue(p["source"].startswith("https://") and p["reason"] and "前後する" in p["note"], i)
        for i in ("curated:054", "curated:069", "curated:051"):      # 乗鞍高原・立山山麓スキー場・横手山ドライブインは外さない(日光白根山ロープウェイ山頂駅は 2027-01-02 に外す側へ。本人の決定)
            self.assertTrue(sa.is_listed(sa.access_on(sites[i], "2027-01-10")), i)

    def test_wrong_period_is_refused(self):
        self.assertTrue(sa.in_closed_period({"from": "05-01", "to": "06-30"}, "2027-06-30"))      # 年をまたがない期間
        self.assertFalse(sa.in_closed_period({"from": "05-01", "to": "06-30"}, "2027-07-01"))
        with self.assertRaises(ValueError):
            sa.check_period({"from": "11/1", "to": "05-14"})

    def test_unnatural_names_are_excluded(self):
        """名前の決まりに当たる地点が、データで全部 excluded になっている(地点を足したときの付け忘れも見つける)。"""
        sites = ex.load_candidate_sites()
        by_user = {"viewpoint:5857411287", "viewpoint:12452733552"}     # 下諏訪町と鎌倉市の「富士山」(利用者の判断 2026-12-17。名前の決まりではない)
        no_entry = {"viewpoint:4838416946", "curated_ext:030", "viewpoint:8108770617"}      # 夜に入れない・閉業(2026-12-27。test_site_data_20261227.py で見る)
        no_entry.add("curated_ext:062")      # 黒部峡谷(欅平)。夜は列車が無い(2027-01-02。test_site_notes_20270102.py で見る)
        no_entry |= {"curated:029", "curated_ext:025", "curated_ext:026"}      # 奥多摩周遊道路の3か所。夜に行けない(2027-01-02。同上)
        no_entry.add("curated_ext:015")      # 日光白根山ロープウェイ山頂駅。泊まれるのは年に10日だけ(2027-01-02。本人の決定。同下)
        no_entry.add("curated:080")      # 三方五湖レインボーライン山頂公園。夜は道路が通れない(2027-01-02。test_night_access_20270102.py で見る)
        self.assertEqual({s["id"] for s in sites if s["access"] == "excluded"} - no_entry,
                         {s["id"] for s in sites if sa.unnatural_name(s["name"])} | by_user)
        self.assertIn("柿木第一トンネル", {s["name"] for s in sites if s["access"] == "excluded"})
        self.assertFalse(sa.unnatural_name("旧トンネル展望台"))
        self.assertFalse(sa.unnatural_name("バラのトンネル"))

    def test_corrected_sites(self):
        """利用者が確かめて直した地点(2026-12-17)。標高は国土地理院の標高タイルの値。"""
        sites = {s["id"]: s for s in ex.load_candidate_sites()}
        fuji, yahiko = sites["curated_ext:032"], sites["curated:063"]
        self.assertEqual((fuji["lat"], fuji["lon"], fuji["elevation_m"], fuji["access"]), (35.39512, 138.73247, 2286.56, None))
        happo = sites["curated_ext:009"]        # 池のほとり(第3ケルンのそば)
        self.assertEqual((happo["lat"], happo["lon"], happo["elevation_m"], happo["access"]), (36.69444, 137.78457, 2069.81, "mountaineering"))
        later = {"curated_ext:008", "curated_ext:015", "curated_ext:026", "curated_ext:044", "curated_ext:060", "curated_ext:062",
                 "curated:029", "curated_ext:001", "curated_ext:002", "curated_ext:016", "curated_ext:017", "curated_ext:025", "curated_ext:033",
                 "curated_ext:048", "curated_ext:055", "curated_ext:061"}     # 2027-01-02 に足した(test_site_notes_20270102.py で見る)
        later |= {"curated:017", "curated:066", "curated:067", "curated:068", "curated:083", "curated:084", "curated:098", "curated_ext:003", "curated_ext:007", "curated_ext:010",
                  "curated_ext:024", "curated:009", "curated:048", "curated:062", "curated:063", "curated:086", "curated_ext:005", "curated_ext:018", "curated_ext:019", "curated_ext:023", "curated_ext:054"}     # 2027-01-02 に足した(test_night_access_20270102.py で見る)
        road = "冬季は交通規制があり、車で通行できない期間があります。出かける前に道路の情報を確かめてください"     # 五合目と宝永山(利用者の決定)
        self.assertEqual({i: s["site_note"] for i, s in sites.items() if s["site_note"] and i not in later},
                         {"curated_ext:032": road, "viewpoint:5566208331": road, "test:須走口五合目": road})     # 須走口は 2026-12-17 その2(仮)。平湯峠は 2026-12-18 に注意から外す側へ
        hoei = sa.notes(sites["viewpoint:5566208331"]["access"], date(2026, 12, 19), sites["viewpoint:5566208331"]["site_note"])
        self.assertEqual(hoei, {"access_note": NOTE, "winter_note": sa.WINTER_NOTE, "site_note": road})
        self.assertEqual((yahiko["lat"], yahiko["lon"], yahiko["elevation_m"]), (37.70487, 138.80972, 594.17))
        self.assertEqual((sites["viewpoint:417314623"]["name"], sites["viewpoint:417314623"]["access"]), ("粟ヶ岳", None))

    def test_source_list_agrees_on_corrected_places(self):
        """利用者が確かめて直した地点は、元の一覧(curated_spots.json)にもあれば同じ名前・座標(2026-12-17 の H2)。"""
        root = Path(ex.STARGAZING_SPOTS_PATH).parent
        load = lambda f: {s["id"]: s for s in json.loads((root / f).read_text(encoding="utf-8"))["spots"]}  # noqa: E731
        src, ans = load("curated_spots.json"), load("stargazing_spots.json")
        fixed = [i for i, s in ans.items() if str(s.get("coordinate_source") or "").startswith("本人の確認")]
        self.assertIn("curated:063", fixed)
        for i in set(fixed) & set(src):
            self.assertEqual([src[i][k] for k in ("name", "lat", "lon")], [ans[i][k] for k in ("name", "lat", "lon")], i)

    def test_every_access_has_a_reason(self):
        data = json.loads(ex.STARGAZING_SPOTS_PATH.read_text(encoding="utf-8"))
        for s in data["spots"] + data["viewpoint_reference"]:
            self.assertEqual("access" in s, bool(s.get("access_note")), s["name"])


@unittest.skipUnless(tci.BSP.exists(), "de421.bsp が無い環境では天文計算のテストをスキップ")
class ExploreTests(unittest.TestCase):
    """_explore を実際に動かす(作りものの 5 地点。「暗い高原」を登山の地点にする)。"""
    NEW_MOON = tci.RequestedNightsTests.NEW_MOON
    explore = tci.RequestedNightsTests.explore
    doc = tci.RequestedNightsTests.doc

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)

    def run_with(self, access, include=False, target="stars", hide=()):
        sites = [dict(s, access=access.get(s["id"]), hide_in_winter=s["id"] in hide) for s in tci.SITES]
        run = functools.partial(ex._explore, include_mountaineering=include)
        nights = [self.NEW_MOON.date()]
        with mock.patch.object(tci, "SITES", sites), mock.patch.object(ex, "_explore", run):
            result, text, calls, cache = self.explore(self.NEW_MOON, target, nights)
        return self.doc(result, target, cache, self.NEW_MOON), text, calls

    def test_hidden_by_default_and_included_on_request(self):
        plain, _, calls = self.run_with({})
        hidden, text, calls2 = self.run_with({"curated:a": "mountaineering"})
        shown, text3, _ = self.run_with({"curated:a": "mountaineering"}, include=True)
        self.assertEqual(calls, calls2)                          # 通信は変わらない
        ids = lambda d, key: {x["site_id"] for x in d[key]}     # noqa: E731
        for key in ("finals", "outlooks"):
            self.assertIn("curated:a", ids(plain, key))
            self.assertEqual(ids(hidden, key), ids(plain, key) - {"curated:a"})
            self.assertEqual(ids(shown, key), ids(plain, key))
        self.assertNotIn("暗い高原", text)
        self.assertIn(NOTE, text3)
        winter = tci.RequestedNightsTests.NEW_MOON.month in sa.WINTER_MONTHS
        for x in shown["finals"] + shown["outlooks"] + shown["requested_nights"][0]["sites"]:     # JSON にも載る
            self.assertIn("site_note", x)
            self.assertEqual(x["winter_note"], sa.WINTER_NOTE if winter and x["site_id"] == "curated:a" else None)
        self.assertEqual({s["site_note"] for s in shown["site_index"]}, {None})
        # 点数・値は変わらない
        pick = lambda d: [x["mean_obstruction"] for x in d["finals"] if x["site_id"] != "curated:a"]     # noqa: E731
        self.assertEqual(pick(hidden), pick(plain))

        a, b = plain["requested_nights"][0], hidden["requested_nights"][0]
        self.assertEqual(b["counts"]["all"]["total"], a["counts"]["all"]["total"] - 1)
        self.assertNotIn("curated:a", {s["site_id"] for s in b["sites"]})
        self.assertEqual([s["site_id"] for s in b["mountaineering_sites"]], ["curated:a"])
        self.assertIsNotNone(b["mountaineering_sites"][0]["night_rank"])
        self.assertEqual(a["cloud_all"], b["cloud_all"])         # 地図の雲の元は全部の地点のまま
        ranks = sorted(s["night_rank"] for s in b["sites"] if s["status"] == "passed" and s["group"] == "primary")
        self.assertEqual(ranks, list(range(1, len(ranks) + 1)))
        self.assertEqual({s["site_id"]: s["access"] for s in hidden["site_index"]}["curated:a"], "mountaineering")
        self.assertEqual(a["mountaineering_sites"], [])

    def test_hide_in_winter(self):
        """印の地点は、冬の夜は引数を付けても・分けて残す一覧(mountaineering_sites)でも出ない。冬でなければ、印が無いときと同じ。"""
        climb = {"curated:a": "mountaineering"}
        listed = lambda d: {x["site_id"] for x in d["finals"] + d["outlooks"] + d["requested_nights"][0]["sites"]     # noqa: E731
                            + d["requested_nights"][0]["mountaineering_sites"]}
        for include in (False, True):
            with mock.patch.object(sa, "WINTER_MONTHS", tuple(range(1, 13))):
                base, _, calls = self.run_with(climb, include)
                doc, text, calls2 = self.run_with(climb, include, hide=("curated:a",))
            self.assertEqual(calls, calls2)                          # 通信は変わらない
            self.assertIn("curated:a", listed(base))
            self.assertEqual(listed(doc), listed(base) - {"curated:a"})
            self.assertNotIn("暗い高原", text)
            self.assertEqual({s["site_id"] for s in doc["site_index"] if s["hide_in_winter"]}, {"curated:a"})
            self.assertEqual(doc["requested_nights"][0]["cloud_all"], base["requested_nights"][0]["cloud_all"])
            pick = lambda d: [(x["site_id"], x["mean_obstruction"]) for x in d["finals"] if x["site_id"] != "curated:a"]     # noqa: E731
            self.assertEqual(pick(doc), pick(base))                  # ほかの地点の値・並びは変わらない
        with mock.patch.object(sa, "WINTER_MONTHS", ()):
            self.assertIn("curated:a", listed(self.run_with(climb, True, hide=("curated:a",))[0]))

    def test_night_with_only_a_mountaineering_site(self):
        others = {s["id"]: "excluded" for s in tci.SITES if s["id"] not in ("curated:a", "curated:d", "viewpoint:c")}
        doc, _, _ = self.run_with({**others, "curated:a": "mountaineering"})
        night = doc["requested_nights"][0]
        self.assertEqual(night["counts"]["all"]["passed"], 0)    # 一覧に出せる地点が無いのに「1 地点」と言わない
        self.assertEqual(len(night["mountaineering_sites"]), 1)
        self.assertEqual(doc["finals"], [])

    def test_excluded_never_comes_back(self):
        doc, _, _ = self.run_with({"curated:a": "excluded"}, include=True)
        self.assertNotIn("curated:a", json.dumps([doc["finals"], doc["outlooks"], doc["requested_nights"][0]["sites"],
                                                  doc["requested_nights"][0]["mountaineering_sites"]]))


class AskedNightTests(unittest.TestCase):
    def data(self):
        site = lambda i, access=None: {"site_id": i, "site_name": i, "status": "passed", "night_rank": 1, "access": access}  # noqa: E731
        return {"schema": "hoshibiyori-explore/1", "requested_nights": [
            {"night_date": "2026-12-19", "sites": [site("a")], "mountaineering_sites": [site("m", "mountaineering")]}]}

    def test_saved_json_is_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            path.write_text(json.dumps(self.data()), encoding="utf-8")
            self.assertEqual(an.passed_count(an.load(path), date(2026, 12, 19)), 1)
            self.assertEqual(an.passed_count(an.load(path, True), date(2026, 12, 19)), 2)

    def test_json_made_with_the_argument_is_filtered(self):
        d = self.data()
        d["requested_nights"][0]["sites"] += d["requested_nights"][0]["mountaineering_sites"]
        self.assertEqual([s["site_id"] for s in sa.night_records(d["requested_nights"][0])], ["a"])
        self.assertEqual([s["site_id"] for s in sa.night_records(d["requested_nights"][0], True)], ["a", "m"])

    def test_map_sentence(self):
        s = {"start": None, "end": None, "hours": None, "obstruction": None, "alr": 1.0, "rank_pct": 5.0, "lat": 36.0, "lon": 138.0}
        self.assertNotIn("登山", anm._info(s))
        self.assertIn(NOTE, anm._info(dict(s, access="mountaineering")))


class ReportTests(unittest.TestCase):
    def test_card_and_map(self):
        f, o = make_final("山", access="mountaineering"), make_outlook("山", access="mountaineering")
        self.assertIn(NOTE, gr._map_site(f)["info"])
        self.assertIn(NOTE, gr._map_outlook_site(o)["info"])
        self.assertEqual(gr.night_card(f, 1, "msm", False)["access_note"], NOTE)
        self.assertNotIn("access_note", gr.night_card(make_final("街"), 1, "msm", False))
        self.assertIn(NOTE, gr._access_badge(f))
        self.assertEqual(gr._access_badge(make_final("街")), "")

    def test_winter_and_site_notes_on_the_card(self):
        """冬山の注意は登山の地点の 11〜5 月の夜だけ。地点ごとの注意は、区分が無くても、いつでも。レポートの HTML から週末ページの札まで届く。"""
        closed = "冬期は通行止めになります"
        winter = make_final("山", access="mountaineering", night_date=date(2026, 12, 19))
        summer = make_final("山", access="mountaineering", night_date=date(2026, 8, 1))
        road = make_final("五合目", site_note=closed, night_date=date(2026, 12, 19))
        self.assertEqual(gr.night_card(winter, 1, "msm", False)["winter_note"], sa.WINTER_NOTE)
        self.assertNotIn("winter_note", gr.night_card(summer, 1, "msm", False))
        self.assertIn(sa.WINTER_NOTE, gr._map_site(winter)["info"])
        self.assertNotIn(sa.WINTER_NOTE, gr._map_site(summer)["info"])
        card = gr.night_card(road, 1, "msm", False)
        self.assertEqual((card.get("access_note"), card.get("winter_note"), card["site_note"]), (None, None, closed))

        page = gr.render_candidate_group([winter, road], "見出し", "説明", "なし")
        cards = [rc.parse_card(c, "カード") for c in rc._find_all(rc.parse_html(page), "div", "cand-card")]
        self.assertEqual((cards[0]["access_note"], cards[0]["winter_note"]), (NOTE, sa.WINTER_NOTE))
        self.assertEqual(cards[1]["site_note"], closed)
        tags = [t for _, t in wp.card_tags(cards[0], "casual", set(), set(), {})]
        self.assertIn(sa.WINTER_NOTE, tags)
        self.assertIn(closed, [t for _, t in wp.card_tags(cards[1], "casual", set(), set(), {})])

    def test_argument(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for parse in (ex.parse_args, gr.parse_args):
                self.assertFalse(parse([]).include_mountaineering)
                self.assertTrue(parse(["--include-mountaineering"]).include_mountaineering)


if __name__ == "__main__":
    unittest.main()
