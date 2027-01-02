"""2027-01-02(本人の決定): 行き方と休みの注意が足りなかった地点と、位置の確かさの印。通信しない。
根拠は docs/site-positions-20270102-report.md「足した注意」。"""
import json
import sys
import unittest
from pathlib import Path

for _p in ("scripts", "tests"):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / _p))

import explore_hoshibiyori as ex
import generate_report as gr
import site_access as sa
import report_courses as rc
import weekend_page as wp
from test_explore_json import make_final
CLOSED = {"curated_ext:013": ("2026-12-06", "2026-12-07", "2027-04-02", "2027-04-03"),     # 陣馬形山キャンプ場
          # 日光白根山ロープウェイ山頂駅は、2027-01-02 に一年中外す側へ(test_night_access_20270102.py で見る)
          "curated_ext:044": ("2027-01-03", "2027-01-04", "2027-04-30", "2027-05-01"),     # 奥只見ダム
          "curated_ext:060": ("2026-11-30", "2026-12-01", "2027-03-31", "2027-04-01")}     # 獅子吼高原
CLOSED["curated_ext:016"] = ("2026-11-30", "2026-12-01", "2027-04-30", "2027-05-01")     # 八方ヶ原(大間々駐車場)
CLOSED["curated_ext:033"] = ("2026-12-09", "2026-12-10", "2027-04-23", "2027-04-24")     # 新屋山神社 奥宮
CLOSED["curated_ext:055"] = ("2026-12-10", "2026-12-11", "2027-03-31", "2027-04-01")     # 池田山
NOTES = {"curated_ext:008": "16時40分", "curated_ext:015": "16時30分", "curated_ext:026": "駐車場は夕方に閉まり",
         "curated_ext:044": "夜だけ通行止め", "curated_ext:060": "ゴンドラは通常17時まで", "curated_ext:062": "16時43分",
         "curated_ext:025": "夜間通行止め", "curated:029": "夜間通行止め", "curated_ext:016": "大間々駐車場へ上がる車道が通行止め",
         "curated_ext:033": "滝沢林道が通行止め", "curated_ext:055": "毎週土曜の21時から翌朝5時", "curated_ext:061": "20時から翌朝6時",
         "curated_ext:048": "茶園は私有地です", "curated_ext:017": "観瀑台は、雪の時期", "curated_ext:002": "1〜2月の営業は18時〜22時",
         "curated_ext:001": "22時から翌朝7時"}
ROUGH = {"curated_ext:011", "curated_ext:037", "curated_ext:041", "curated_ext:050", "curated_ext:057"}     # 範囲が広い
UNKNOWN = {"curated_ext:006", "curated_ext:021", "curated_ext:029", "curated_ext:030", "curated_ext:043", "curated_ext:053"}     # 確かめられていない
LIFT = ("curated_ext:008", "curated_ext:015", "curated_ext:060", "curated_ext:062")


class SiteNotes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sites = {s["id"]: s for s in ex.load_candidate_sites()}

    def test_hidden_only_while_closed(self):
        """期間の両端の夜まで外し、登山の引数を付けても出さない。期間の前後は今までどおり出る。"""
        for i, days in CLOSED.items():
            got = [sa.is_listed(sa.access_on(self.sites[i], d), inc) for inc in (False, True) for d in days]
            self.assertEqual(got, [True, False, False, True] * 2, i)
            p = self.sites[i]["closed_period"]
            self.assertTrue(p["source"].startswith("https://") and p["reason"] and "前後する" in p["note"], i)

    def test_keyakidaira_is_never_listed(self):
        """黒部峡谷(欅平)は、夜は列車が無いので、一年中、登山の引数を付けても出さない(本人の決定)。"""
        for d in ("2027-01-10", "2027-05-10", "2027-08-10", "2027-11-30"):
            for inc in (False, True):
                self.assertFalse(sa.is_listed(sa.access_on(self.sites["curated_ext:062"], d), inc), d)

    def test_okutama_road_is_never_listed(self):
        """奥多摩周遊道路の3か所は、夜に行けないので、一年中、登山の引数を付けても出さない(本人の決定)。データは残す。"""
        for i in ("curated:029", "curated_ext:025", "curated_ext:026"):
            self.assertEqual(self.sites[i]["access"], sa.EXCLUDED, i)
            for d in ("2027-01-10", "2027-05-10", "2027-08-10", "2027-11-30"):
                for inc in (False, True):
                    self.assertFalse(sa.is_listed(sa.access_on(self.sites[i], d), inc), (i, d))

    def test_excluded_spots_have_a_short_mark(self):
        """一年中外している撮影地(spots)には短い印があり、ほかには無い(ビヨリビューが写す。本人の決定)。"""
        with open(ex.ROOT / "stargazing_spots.json", encoding="utf-8") as f:
            spots = json.load(f)["spots"]
        self.assertEqual({s["id"]: s["excluded_mark"] for s in spots if "excluded_mark" in s},
                         {"curated:029": "夜は行けない", "curated_ext:025": "夜は行けない", "curated_ext:026": "夜は行けない",
                          "curated_ext:062": "夜は行けない", "curated:080": "夜は行けない", "curated_ext:015": "夜は行けない", "curated_ext:030": "閉業"})
        for s in spots:
            self.assertEqual(s.get("access") == sa.EXCLUDED, s.get("excluded_mark") in sa.EXCLUDED_MARKS, s["name"])

    def test_notes_are_shown(self):
        for i, words in NOTES.items():
            self.assertIn(words, sa.notes(self.sites[i]["access"], "2027-07-10", self.sites[i]["site_note"])["site_note"], i)

    def test_places_without_night_transport_are_not_casual(self):
        """夜に動かない乗り物でしか行けない地点は、気軽コースに入れない。"""
        for i in LIFT:
            s = self.sites[i]
            self.assertTrue(s["requires_lift_access"], i)
            self.assertFalse(gr.is_casual_site(s["name"], s["municipality"], s["lat"], s["lon"], s["requires_lift_access"]), i)

    def test_position_marks(self):
        """位置が確かでない印は 11 か所だけ。知らない文は受けない。"""
        got = {i: s["position_note"] for i, s in self.sites.items() if s["position_note"]}
        self.assertEqual(got, {**dict.fromkeys(ROUGH, "位置は目安"), **dict.fromkeys(UNKNOWN, "位置は未確認")})
        with self.assertRaises(ValueError):
            sa.check_position("位置はたぶん")

    def test_position_mark_reaches_every_page(self):
        """印は、レポートのカード・地図の文・週末ページの札・聞かれた夜の地図の文まで届く。付いていない地点には出ない。"""
        mark = "位置は目安"
        c, plain = make_final("高原", position_note=mark), make_final("街")
        self.assertIn(mark, gr._map_site(c)["info"])
        self.assertEqual(gr.night_card(c, 1, "msm", False)["position_note"], mark)
        cards = [rc.parse_card(n, "カード") for n in rc._find_all(rc.parse_html(gr.render_candidate_group([c, plain], "見出し", "説明", "なし")), "div", "cand-card")]
        self.assertEqual([x.get("position_note") for x in cards], [mark, None])
        self.assertIn(("", mark), wp.card_tags(cards[0], "casual", set(), set(), {}))
        self.assertEqual(sa.notes_sentence(None, "2027-07-10", None, mark), "位置は目安。")


if __name__ == "__main__":
    unittest.main()
