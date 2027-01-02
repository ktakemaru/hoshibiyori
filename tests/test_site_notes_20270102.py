"""2027-01-02(本人の決定): 行き方と休みの注意が足りなかった 7 か所。通信しない。
根拠は docs/site-positions-20270102-report.md「足した注意」。"""
import unittest

import explore_hoshibiyori as ex
import generate_report as gr
import site_access as sa

CLOSED = {"curated_ext:013": ("2026-12-06", "2026-12-07", "2027-04-02", "2027-04-03"),     # 陣馬形山キャンプ場
          "curated_ext:015": ("2026-11-08", "2026-11-09", "2027-06-03", "2027-06-04"),     # 日光白根山ロープウェイ山頂駅
          "curated_ext:044": ("2027-01-03", "2027-01-04", "2027-04-30", "2027-05-01"),     # 奥只見ダム
          "curated_ext:060": ("2026-11-30", "2026-12-01", "2027-03-31", "2027-04-01")}     # 獅子吼高原
NOTES = {"curated_ext:008": "16時40分", "curated_ext:015": "16時30分", "curated_ext:026": "駐車場は夕方に閉まり",
         "curated_ext:044": "夜だけ通行止め", "curated_ext:060": "ゴンドラは通常17時まで", "curated_ext:062": "16時43分"}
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

    def test_notes_are_shown(self):
        for i, words in NOTES.items():
            self.assertIn(words, sa.notes(self.sites[i]["access"], "2027-07-10", self.sites[i]["site_note"])["site_note"], i)

    def test_places_without_night_transport_are_not_casual(self):
        """夜に動かない乗り物でしか行けない地点は、気軽コースに入れない。"""
        for i in LIFT:
            s = self.sites[i]
            self.assertTrue(s["requires_lift_access"], i)
            self.assertFalse(gr.is_casual_site(s["name"], s["municipality"], s["lat"], s["lon"], s["requires_lift_access"]), i)


if __name__ == "__main__":
    unittest.main()
