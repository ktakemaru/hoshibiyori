"""2027-01-02(本人の決定): 冬の休み 7 か所、泊まる人だけの 14 か所、夜に時間の制限がある 15 か所、一年中外す 1 か所。通信しない。
根拠は docs/night-access-20270102.md。"""
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

for _p in ("scripts", "tests"):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / _p))

import explore_hoshibiyori as ex
import generate_report as gr
import site_access as sa
from test_explore_json import make_final

WINTER = {
    "curated:063": ("12-01", "03-31"),
    "curated:065": ("11-16", "04-21"),
    "curated:064": ("11-16", "04-21"),
    "curated_ext:012": ("11-20", "04-21"),
    "curated:047": ("11-30", "04-23"),
    "curated:061": ("12-01", "04-30"),
    "curated_ext:040": ("12-01", "04-05"),
}
STAY = {"curated:017", "curated:066", "curated:067", "curated:068", "curated:083", "curated:084", "curated:098",
        "curated_ext:003", "curated_ext:007", "curated_ext:008", "curated_ext:010", "curated_ext:015", "curated_ext:024", "curated_ext:061"}
LIMITED = {"curated:009", "curated:048", "curated:062", "curated:063", "curated:086", "curated_ext:001", "curated_ext:002", "curated_ext:005",
           "curated_ext:018", "curated_ext:019", "curated_ext:023", "curated_ext:044", "curated_ext:054", "curated_ext:055", "curated_ext:060"}
OUT = "curated:080"     # 三方五湖レインボーライン山頂公園


class NightAccess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sites = {s["id"]: s for s in ex.load_candidate_sites()}
        cls.spots = json.loads((ex.ROOT / "stargazing_spots.json").read_text(encoding="utf-8"))["spots"]

    def listed(self, i, night, include=False):
        return sa.is_listed(sa.access_on(self.sites[i], night), include)

    def test_winter_closures(self):
        """期間の両端の夜まで外し、その前と後の夜は今までどおり出る。"""
        for i, (a, b) in WINTER.items():
            first, last = date.fromisoformat(f"2026-{a}"), date.fromisoformat(f"2027-{b}")
            for include in (False, True):
                got = [self.listed(i, d, include) for d in (first - timedelta(days=1), first, date(2027, 1, 10), last, last + timedelta(days=1))]
                self.assertEqual(got, [True, False, False, False, True], i)
            p = self.sites[i]["closed_period"]
            self.assertTrue(p["source"].startswith("https://") and p["reason"] and "前後する" in p["note"], i)

    def test_rainbow_line_is_never_listed(self):
        for d in ("2027-01-10", "2027-05-10", "2027-08-10", "2027-11-30"):
            for include in (False, True):
                self.assertFalse(self.listed(OUT, d, include), d)

    def test_night_marks(self):
        """印は調べて分かった所だけ。未確認の所には付けない。一年中外している所には付けない。"""
        got = {s["id"]: s["night_mark"] for s in self.spots if "night_mark" in s}
        self.assertEqual(got, {**dict.fromkeys(STAY, sa.STAY_ONLY), **dict.fromkeys(LIMITED, sa.LIMITED_HOURS)})
        for s in self.spots:
            if "night_mark" in s:
                self.assertIn(s["night_mark"], sa.NIGHT_MARKS)
                self.assertTrue(s["site_note"] and s.get("access") != sa.EXCLUDED, s["name"])
            self.assertEqual((s.get("site_note") or "").startswith(sa.STAY_ONLY), s.get("night_mark") == sa.STAY_ONLY, s["name"])

    def test_still_listed_in_season(self):
        """泊まれば夜もいられる所と、時間の制限がある所は、外さない。"""
        for i in STAY | LIMITED:
            self.assertTrue(self.listed(i, "2027-08-10"), i)

    def test_stay_only_is_shown_on_the_card_and_the_map(self):
        """日帰りでは行けないことが、カードと地図の文で分かる。"""
        c = make_final("宿", site_note=self.sites["curated:066"]["site_note"])
        for text in (gr._map_site(c)["info"], gr.render_candidate_group([c], "見出し", "説明", "なし")):
            self.assertIn("泊まる人だけ(日帰りでは行けません)", text)


if __name__ == "__main__":
    unittest.main()
