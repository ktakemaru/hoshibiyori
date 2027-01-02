"""2027-01-02(本人の決定): 冬の休み 7 か所、泊まる人だけの 13 か所(宿が休みの期間は外す)、夜に時間の制限がある 15 か所、一年中外す 2 か所。通信しない。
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
        "curated_ext:003", "curated_ext:007", "curated_ext:008", "curated_ext:010", "curated_ext:024", "curated_ext:061"}
LIMITED = {"curated:009", "curated:048", "curated:062", "curated:063", "curated:086", "curated_ext:001", "curated_ext:002", "curated_ext:005",
           "curated_ext:018", "curated_ext:019", "curated_ext:023", "curated_ext:044", "curated_ext:054", "curated_ext:055", "curated_ext:060"}
OUT = ("curated:080", "curated_ext:015")     # 三方五湖レインボーライン山頂公園、日光白根山ロープウェイ山頂駅
LODGING = {
    "curated:017": [("12-25", "02-29")],
    "curated:066": [("11-24", "04-14")],
    "curated:067": [("11-11", "04-14")],
    "curated:068": [("11-24", "04-14")],
    "curated:083": [("10-18", "06-19")],
    "curated:098": [("12-29", "01-03"), ("2027-01-12", "2027-02-05")],
    "curated_ext:007": [("2027-01-27", "2027-02-04")],
    "curated_ext:008": [("10-25", "06-05")],
    "curated_ext:010": [("11-15", "04-19")],
    "curated_ext:061": [("11-04", "06-01")],
}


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

    def test_hidden_while_the_lodging_is_closed(self):
        """宿が休みの期間の両端の夜まで外す。休みの前の夜は出る。明けた夜は、道路の冬の休みが続いていなければ出る。"""
        self.assertEqual({i: [(p["from"], p["to"]) for p in s["lodging_closed"]] for i, s in self.sites.items() if s["lodging_closed"]}, LODGING)
        self.assertLessEqual(set(LODGING), STAY)
        for i, periods in LODGING.items():
            for p, (a, b) in zip(self.sites[i]["lodging_closed"], periods):
                if len(a) == 5:
                    a, b = ("2027-" + a, "2028-" + b) if a > b else ("2027-" + a, "2027-" + b)
                first, last = date.fromisoformat(a), date.fromisoformat(b)
                for include in (False, True):
                    got = [self.listed(i, d, include) for d in (first - timedelta(days=1), first, last, last + timedelta(days=1))]
                    self.assertEqual(got, [True, False, False, True], (i, a))
                self.assertTrue(p["source"].startswith("http") and p["reason"] and p["note"], i)

    def test_lodging_period_forms(self):
        """年つきの期間は、その年だけ。逆の期間と、日付でない値は受けない。"""
        once = [{"from": "2027-01-12", "to": "2027-02-05"}]
        self.assertEqual([sa.in_lodging_closed(once, d) for d in ("2027-01-11", date(2027, 1, 12), "2027-02-05", "2027-02-06", "2028-01-20")],
                         [False, True, True, False, False])
        for bad in ({"from": "2027-02-05", "to": "2027-01-12"}, {"from": "2/1", "to": "03-01"}):
            with self.assertRaises(ValueError):
                sa.check_lodging([bad])

    def test_never_listed(self):
        for i in OUT:
            for d in ("2027-01-10", "2027-07-11", "2027-08-10", "2027-11-30"):
                for include in (False, True):
                    self.assertFalse(self.listed(i, d, include), (i, d))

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
