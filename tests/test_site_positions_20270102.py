"""2027-01-02(本人の決定): 外部の一覧から足した 62 か所のうち 39 か所(28 か所と、あとの 11 か所)の位置の直し。通信しない。
根拠は docs/site-positions-20270102-report.md。"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXED = {
    "curated_ext:003": (36.22582, 138.10742, 2033.28, "長野県", "松本市"),
    "curated_ext:008": (36.76976, 137.80894, 1892.7, "長野県", "小谷村"),
    "curated_ext:013": (35.67291, 137.98308, 1422.17, "長野県", "中川村"),
    "curated_ext:014": (36.66643, 138.53444, 2151.39, "群馬県", "中之条町"),
    "curated_ext:015": (36.8068, 139.3551, 1995.17, "群馬県", "片品村"),
    "curated_ext:018": (36.5971, 138.9735, 870.71, "群馬県", "高山村"),
    "curated_ext:022": (36.05723, 139.11299, 575.06, "埼玉県", "秩父市"),
    "curated_ext:023": (35.92571, 138.93041, 1080.94, "埼玉県", "秩父市"),
    "curated_ext:024": (36.12474, 139.0237, 493.82, "埼玉県", "神川町"),
    "curated_ext:026": (35.73772, 139.02244, 1324.92, "東京都", "檜原村"),
    "curated_ext:028": (35.19418, 139.61178, 28.12, "神奈川県", "横須賀市"),
    "curated_ext:031": (35.52768, 140.45222, 0.04, "千葉県", "九十九里町"),
    "curated_ext:036": (35.7359, 138.85333, 1902.1, "山梨県", "甲州市"),
    "curated_ext:038": (36.86643, 138.17502, 742.78, "新潟県", "妙高市"),
    "curated_ext:039": (37.15227, 139.12989, 1073.14, "新潟県", "魚沼市"),
    "curated_ext:040": (37.10116, 138.61963, 324.52, "新潟県", "十日町市"),
    "curated_ext:042": (37.02551, 138.61801, 563.54, "新潟県", "津南町"),
    "curated_ext:044": (37.15343, 139.24954, 745.0, "新潟県", "魚沼市"),
    "curated_ext:045": (35.18457, 137.93174, 500.91, "静岡県", "浜松市"),
    "curated_ext:046": (34.84724, 137.6022, 304.98, "静岡県", "浜松市"),
    "curated_ext:047": (34.86295, 138.84363, 896.1, "静岡県", "西伊豆町"),
    "curated_ext:049": (35.11993, 137.47854, 909.34, "愛知県", "設楽町"),
    "curated_ext:052": (35.18716, 137.57818, 1110.21, "愛知県", "設楽町"),
    "curated_ext:054": (35.42137, 136.4067, 1246.02, "滋賀県", "米原市"),
    "curated_ext:056": (36.18078, 137.5306, 1684.04, "岐阜県", "高山市"),
    "curated_ext:059": (37.20962, 136.68316, 3.66, "石川県", "志賀町"),
    "curated_ext:060": (36.44654, 136.64877, 640.59, "石川県", "白山市"),
    "curated_ext:062": (36.6964, 137.65867, 571.02, "富山県", "黒部市"),
    # 同じ日に、あとから直した 11 か所
    "curated_ext:001": (35.36775, 137.66846, 1116.38, "長野県", "阿智村"),
    "curated_ext:002": (35.35352, 137.67073, 1188.43, "長野県", "阿智村"),
    "curated_ext:004": (36.09271, 138.18503, 1712.22, "長野県", "諏訪市"),
    "curated_ext:016": (36.90058, 139.81755, 1277.44, "栃木県", "矢板市"),
    "curated_ext:017": (37.12152, 139.99896, 1129.71, "栃木県", "那須町"),
    "curated_ext:025": (35.76669, 139.0336, 999.38, "東京都", "奥多摩町"),
    "curated_ext:033": (35.39887, 138.7731, 1641.58, "山梨県", "富士吉田市"),
    "curated_ext:048": (35.08504, 138.45319, 501.71, "静岡県", "静岡市"),
    "curated_ext:051": (34.72288, 137.03708, 0.64, "愛知県", "西尾市"),
    "curated_ext:055": (35.43876, 136.52801, 799.54, "岐阜県", "池田町"),
    "curated_ext:061": (36.49094, 137.45496, 1137.82, "富山県", "富山市"),
}


def rows(name):
    return {s["id"]: s for s in json.loads((ROOT / name).read_text(encoding="utf-8"))["spots"]}


class Positions(unittest.TestCase):
    def test_fixed_places(self):
        s = rows("stargazing_spots.json")
        self.assertEqual(len(FIXED), 39)
        for i, want in FIXED.items():
            self.assertEqual(tuple(s[i][k] for k in ("lat", "lon", "elevation_m", "prefecture", "municipality")), want, s[i]["name"])

    def test_two_lists_agree(self):
        """答えに使う一覧と光害の一覧で、全地点の名前・県・位置・区分が同じ。"""
        a, b = rows("stargazing_spots.json"), rows("stargazing_spots.bm.json")
        self.assertEqual(list(a), list(b))
        for i in a:
            for k in ("name", "prefecture", "lat", "lon", "site_type"):
                self.assertEqual(a[i][k], b[i][k], (i, k))

    def test_others_keep_the_place_of_the_source_list(self):
        """直していない地点は、元の CSV の位置のまま(本人が前に直した八方池・富士山五合目を除く)。"""
        with open(ROOT / "external_spots_20260907.csv", encoding="utf-8") as f:
            src = {r["場所名"].strip(): tuple(map(float, r["位置情報"].split(","))) for r in csv.DictReader(f)}
        rest = [s for s in rows("stargazing_spots.json").values()
                if s["origin"] == "curated_external" and s["id"] not in FIXED and s["id"] not in ("curated_ext:009", "curated_ext:032")]
        self.assertEqual(len(rest), 21)
        for s in rest:
            self.assertEqual((s["lat"], s["lon"]), src[s["name"]], s["name"])
