"""地点の「行き方」の区分(stargazing_spots.json の access)と、ふだんの一覧から外す決まり(利用者の決定 2026-12-16)。

- car(車で行ける)/ short_walk(駐車場やバス停から歩いて短時間)/ mountaineering(登山が必要)/ excluded(星空の観察地として不自然)。
- 欄の無い地点は None。今までどおり、ふだんの一覧に出る(推測で埋めない)。
- mountaineering は、登山を前提に聞かれたとき(--include-mountaineering)だけ一覧に入れる。excluded は引数を付けても入れない。
- スコア・足切りの計算は変えない。計算が終わった候補を、並べる前に外すだけ。"""
from __future__ import annotations

from typing import Callable, Iterable

CAR, SHORT_WALK, MOUNTAINEERING, EXCLUDED = "car", "short_walk", "mountaineering", "excluded"
ACCESS_VALUES = (CAR, SHORT_WALK, MOUNTAINEERING, EXCLUDED)
MOUNTAINEERING_NOTE = "登山が必要(一般向けではありません)"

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
