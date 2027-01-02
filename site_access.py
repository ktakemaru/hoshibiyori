"""地点の「行き方」の区分(stargazing_spots.json の access)と、ふだんの一覧から外す決まり(利用者の決定 2026-12-16)。

- car(車で行ける)/ short_walk(駐車場やバス停から歩いて短時間)/ mountaineering(登山が必要)/ excluded(星空の観察地として不自然・夜に入れない・閉業や受け入れ中止)。
- 欄の無い地点は None。今までどおり、ふだんの一覧に出る(推測で埋めない)。
- mountaineering は、登山を前提に聞かれたとき(--include-mountaineering)だけ一覧に入れる。excluded は引数を付けても入れない。
- スコア・足切りの計算は変えない。計算が終わった候補を、並べる前に外すだけ。
- 添える注意(2026-12-17): 登山の地点で、その夜が冬山の月なら WINTER_NOTE。地点ごとの注意は、データの site_note(区分に関係なく、いつも添える)。
- hide_in_winter の印がある地点(2026-12-17。富士山頂だけ)は、冬山の月の夜だけ excluded と同じに扱う(--include-mountaineering でも出さない)。
- closed_period がある地点(2026-12-17 夜。乗鞍畳平・上高地・立山の 3 か所。2026-12-18 に平湯峠・渋峠・草津白根山火口展望台・野反湖・栂池自然園、その3 で白駒の池・美ヶ原高原・美ヶ原自然保護センター・王ヶ頭・伊吹山ドライブウェイ・笹ヶ峰高原・枝折峠・有峰湖)は、道路・乗り物が止まる期間の夜だけ、同じに扱う。
  2026-12-27 に、施設の休業の期間(日原鍾乳洞・野辺山宇宙電波観測所の年末年始)も同じ欄に載せた。
  2027-01-02 に陣馬形山キャンプ場・日光白根山ロープウェイ山頂駅・奥只見ダム・獅子吼高原・黒部峡谷(欅平)を足した。
  2027-01-02 に八方ヶ原(大間々駐車場)・新屋山神社 奥宮・池田山も足した。
  2027-01-02 に弥彦山・白雲台・ドンデン高原・高ボッチ高原・甘利山・星峠の棚田・美人林も足した(冬の通行止め・駐車場)。
  期間は地点ごとのデータ(from・to は MM-DD。両端を含む。出典の URL つき。年によって日が前後する)。
- lodging_closed がある地点(2027-01-02)は、「泊まる人だけ」の地点で、宿が休みの期間の夜だけ、同じに扱う。期間は 1 つの地点に複数あってよく、YYYY-MM-DD なら、その年だけ(工事・点検など)。
- position_note がある地点(2027-01-02)は、位置が確かでない印を名前の近くに出す(POSITION_NOTES の2種類。点数・並びは変えない)。"""
from __future__ import annotations

from datetime import date
from typing import Callable, Iterable

CAR, SHORT_WALK, MOUNTAINEERING, EXCLUDED = "car", "short_walk", "mountaineering", "excluded"
ACCESS_VALUES = (CAR, SHORT_WALK, MOUNTAINEERING, EXCLUDED)
MOUNTAINEERING_NOTE = "登山が必要(一般向けではありません)"
WINTER_MONTHS = (11, 12, 1, 2, 3, 4, 5)     # 冬山の注意を付ける月・冬は出さない地点を外す月(夜の始まりの日付。仮の値。利用者の決定 2026-12-17)
WINTER_NOTE = "冬山です。雪山の装備と経験が無い場合は行かないでください"

# 位置の確かさの印(利用者の決定 2027-01-02)。「目安」は範囲が広く1点に決められない地点、「未確認」は正しい位置を確かめられていない地点。
# データにはこの文をそのまま入れる(ビヨリビューも同じ項目を読む)
POSITION_NOTES = ("位置は目安", "位置は未確認")

# 一年中、一覧から外している撮影地(spots の excluded)に付ける短い印(excluded_mark。利用者の決定 2027-01-02)。
# hoshibiyori の画面には出さない(外しているため)。ビヨリビューがこの文をそのまま写し、検索結果に出す
EXCLUDED_MARKS = ("夜は行けない", "閉業")

# 一覧には出すが、夜に制限があると確かめた撮影地に付ける短い印(night_mark。利用者の決定 2027-01-02)。
# hoshibiyori の画面では site_note の文で伝える(「泊まる人だけ」の地点は、文もこの語で始める)。印はビヨリビューがそのまま写す。
# 印が無いのは「問題なし」の意味ではない(夜に行けるか未確認の撮影地が多い)
STAY_ONLY, LIMITED_HOURS = "泊まる人だけ", "夜は時間の制限あり"
NIGHT_MARKS = (STAY_ONLY, LIMITED_HOURS)

# 名前を見て除く語(星空の観察地として不自然な名前。利用者の決定 2026-12-16)。見晴らし地点のように見える名前は除かない
UNNATURAL_NAME_WORDS = ("トンネル", "隧道", "ガード下", "地下壕")
VIEWPOINT_NAME_WORDS = ("展望", "見晴")
# 語に当たるが、道路・鉄道のトンネルとは言い切れないので除かない地点(人が見て決める)
NAME_KEPT = ("バラのトンネル",)


def unnatural_name(name: str) -> bool:
    """名前だけで、星空の観察地として不自然と分かるか。"""
    return (any(w in name for w in UNNATURAL_NAME_WORDS) and not any(w in name for w in VIEWPOINT_NAME_WORDS)
            and name not in NAME_KEPT)


def check_access(value):
    """区分の値を確かめて返す。知らない値は ValueError(黙って「ふだんの一覧に出る」にしない)。"""
    if value is not None and value not in ACCESS_VALUES:
        raise ValueError(f"access の値が不正: {value!r}")
    return value


def check_position(value):
    """位置の確かさの印を確かめて返す。知らない文は ValueError。"""
    if value is not None and value not in POSITION_NOTES:
        raise ValueError(f"position_note の値が不正: {value!r}")
    return value


def is_winter(night: date | str) -> bool:
    """冬山の月の夜か。night は夜の始まりの日付(date か YYYY-MM-DD)。"""
    d = date.fromisoformat(night[:10]) if isinstance(night, str) else night
    return d.month in WINTER_MONTHS


def check_period(value):
    """closed_period の形を確かめて返す(from・to が MM-DD の日付)。合わなければ ValueError(黙って「いつでも行ける」にしない)。"""
    if value is None:
        return None
    for k in ("from", "to"):
        date.fromisoformat(f"2028-{value[k]}")     # うるう年の 02-29 も日付として受ける
    return value


def in_closed_period(period: dict | None, night: date | str) -> bool:
    """夜の始まりの日付が、道路・乗り物の止まる期間か施設の休業の期間(毎年。年をまたいでよい)に入るか。"""
    if not period:
        return False
    md = (night if isinstance(night, str) else night.isoformat())[5:10]
    a, b = period["from"], period["to"]
    return a <= md <= b if a <= b else md >= a or md <= b


def check_lodging(value):
    """lodging_closed(期間の list)の形を確かめて返す。from・to は両方 MM-DD(毎年)か、両方 YYYY-MM-DD(その年だけ)。"""
    for p in value or []:
        if len(p["from"]) == 5:
            check_period(p)
        elif date.fromisoformat(p["from"]) > date.fromisoformat(p["to"]):
            raise ValueError(f"lodging_closed の期間が逆: {p!r}")
    return value


def in_lodging_closed(periods: list | None, night: date | str) -> bool:
    """夜の始まりの日付が、宿が休みの期間のどれかに入るか(両端を含む)。"""
    day = (night if isinstance(night, str) else night.isoformat())[:10]
    return any(in_closed_period(p, day) if len(p["from"]) == 5 else p["from"] <= day <= p["to"] for p in periods or [])


def access_on(site: dict, night: date | str) -> str | None:
    """その夜の区分。hide_in_winter の地点は冬山の月の夜だけ、closed_period・lodging_closed の地点はその期間の夜だけ excluded(一覧に出さない)。
    ほかは地点の区分のまま。"""
    hidden = (site.get("hide_in_winter") and is_winter(night)) or in_closed_period(site.get("closed_period"), night)
    hidden = hidden or in_lodging_closed(site.get("lodging_closed"), night)
    return EXCLUDED if hidden else site.get("access")


def is_listed(access: str | None, include_mountaineering: bool = False) -> bool:
    """一覧に出す地点か。"""
    if access == EXCLUDED:
        return False
    return access != MOUNTAINEERING or include_mountaineering


def listed(items: Iterable, include_mountaineering: bool = False, access_of: Callable | None = None) -> list:
    """一覧に出すものだけ(並びはそのまま)。access_of は item → 区分(省くと item.access)。"""
    get = access_of or (lambda x: getattr(x, "access", None))
    return [x for x in items if is_listed(get(x), include_mountaineering)]


def access_note(access: str | None) -> str | None:
    """カード・地図・画面に添える文。添えるものが無ければ None。"""
    return MOUNTAINEERING_NOTE if access == MOUNTAINEERING else None


def winter_note(access: str | None, night: date | str | None) -> str | None:
    """登山の地点に、冬山の月の夜だけ添える注意。night は夜の始まりの日付(date か YYYY-MM-DD)。添えるものが無ければ None。"""
    if access != MOUNTAINEERING or night is None:
        return None
    return WINTER_NOTE if is_winter(night) else None


def notes(access: str | None, night: date | str | None, site_note: str | None = None,
          position_note: str | None = None) -> dict[str, str]:
    """カード・地図・画面に添える文(無いものは入れない)。position_note=位置の確かさの印、access_note=登山が必要、winter_note=冬山、site_note=地点ごとの注意。"""
    found = {"position_note": position_note, "access_note": access_note(access), "winter_note": winter_note(access, night), "site_note": site_note}
    return {k: v for k, v in found.items() if v}


def notes_sentence(access: str | None, night: date | str | None, site_note: str | None = None,
                   position_note: str | None = None) -> str:
    """地図の地点の文に足す文(それぞれ「。」で終わる。無ければ空)。"""
    return "".join(f"{v}。" for v in notes(access, night, site_note, position_note).values())


def night_records(req: dict, include_mountaineering: bool = False) -> list[dict]:
    """探索の JSON の聞かれた夜(requested_nights の 1 夜)から、一覧に出す地点の記録。
    登山の地点は、引数を付けて作った JSON なら sites に、付けずに作った JSON なら mountaineering_sites にある。"""
    sites = [s for s in req.get("sites") or [] if isinstance(s, dict)]
    out = [s for s in sites if is_listed(s.get("access"), include_mountaineering)]
    if include_mountaineering:
        have = {s.get("site_id") for s in out}
        out += [s for s in req.get("mountaineering_sites") or [] if isinstance(s, dict) and s.get("site_id") not in have]
    return out


def add_access_argument(ap) -> None:
    """--include-mountaineering(explore・generate_report・asked_night で共通)。"""
    ap.add_argument("--include-mountaineering", action="store_true",
                    help="登山が必要な地点も一覧に入れる(山小屋・テント泊・登山して、のように登山を前提に聞かれたときだけ付ける)")
