"""1つの夜を聞かれたとき(「明日のおすすめ」「今夜はどう?」「29日の夜は?」)に、保存済みの探索の JSON で答えてよいかと、
その夜が候補に無い理由の1文を出す(通信しない・計算しない・書かない)。2026-11-29 追加(AGENTS.md 第11節の7)。

使い方:
    py -X utf8 scripts/asked_night.py --night 2026-11-29                 # 既定: <データ領域>/out/explore_milkyway.json
    py -X utf8 scripts/asked_night.py --night 2026-11-29 --target stars  # <データ領域>/out/explore_stars.json
    py -X utf8 scripts/asked_night.py --night 2026-11-29 --json out/x.json

出力は3行。1行目「判定: 使える|探索が要る|調べられない」、2行目「理由: <1文>」(言うことが無ければ「理由: なし」)、
3行目「保存先: <JSON の絶対パス>」(探索の `--json-out` にはこのパスを渡す。読む所と書く所をそろえるため)。
終了コード: 0=保存で答えてよい / 3=`--nights` つきの探索が要る(保存が無い・期限切れ・その夜を調べていない) /
            4=探索しても調べられない夜(走査する夜の外・予報の範囲の外・暗い時間帯が無い)。

- 理由は JSON の `requested_nights`(先に見る)・`scanned_nights`・`nights`・`finals`/`outlooks` だけから作る。
  データに理由が無いときは理由を作らず「…は <日付> の夜を調べていません」とだけ言う。
- 「期限内」は、その夜の予報の区分(MSM/ECMWF)の雲量の保存の期限(`grid_cache.CACHE_TTL_SEC`)を、JSON の
  `generated_at` からの経過に当てはめて決める(仮の決まり、2026-11-29。変えるときは `is_fresh` の1か所)。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "step5_cloud_forecast"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
from hb_paths import DATA_ROOT  # noqa: E402

JST = timezone(timedelta(hours=9))
DEFAULT_JSON = "out/explore_{target}.json"   # 探索の JSON の保存先(仮の決まり、2026-11-29。データ領域からの相対)
MORNING_END_HOUR = 11                        # これより前に作った同じ日の探索を「今朝の探索」と呼ぶ

USE, NEED_EXPLORE, CANNOT = "使える", "探索が要る", "調べられない"
EXIT = {USE: 0, NEED_EXPLORE: 3, CANNOT: 4}

# 理由のコード → 文の部品(コードはスキーマ hoshibiyori-explore/1 の値)。後ろに「らず」か「っていませんが」を付ける
NOT_SELECTED = {
    "not_in_top_n": "月の条件で上位{top}夜に入",
    "no_moon_free_window": "月の無い暗い時間帯が無いため候補の夜に入",
    "no_astronomical_darkness": "暗い時間帯が無いため候補の夜に入",
    "no_sunset_or_sunrise": "日の入りか日の出が無いため候補の夜に入",
}
NONE_REASON = {
    "out_of_scanned_range": "探索する{scan}夜の外のため",
    "out_of_forecast_range": "雲の予報の範囲の外のため",
    "reference_forecast_not_fetched": "基準の地点の予報をその回に取っていないため",
    "no_astronomical_darkness": "暗い時間帯が無いため",
    "no_sunset_or_sunrise": "日の入りか日の出が無いため",
}
PERMANENT = {"out_of_scanned_range", "out_of_forecast_range", "no_astronomical_darkness", "no_sunset_or_sunrise"}  # その回の時点で、探索しても調べられない(期限内の保存のときだけ「調べられない」にする)


def md(d: date) -> str:
    return f"{d.month}/{d.day}"


def run_label(data: dict, now: datetime) -> str:
    """「今朝の探索」「今日の探索」「昨日の探索」「11/27 の探索」。作った時刻が分からなければ「保存した探索」。"""
    try:
        made = datetime.fromisoformat(data["generated_at"]).astimezone(JST)
    except (KeyError, TypeError, ValueError):
        return "保存した探索"
    today = now.astimezone(JST).date()
    if made.date() == today:
        return "今朝の探索" if made.hour < MORNING_END_HOUR else "今日の探索"
    if made.date() == today - timedelta(days=1):
        return "昨日の探索"
    return f"{md(made.date())} の探索"


def _find(items, night: date) -> dict | None:
    for item in items or []:
        if isinstance(item, dict) and item.get("night_date") == night.isoformat():
            return item
    return None


def _has_candidates(data: dict, night: date) -> bool:
    return any(_find([c], night) for c in (data.get("finals") or []) + (data.get("outlooks") or []))


def regime_of(data: dict, night: date) -> str | None:
    req = _find(data.get("requested_nights"), night) or {}
    scan = _find(data.get("scanned_nights"), night) or {}
    return req.get("forecast_regime") or req.get("regime") or scan.get("regime")


def is_fresh(data: dict, night: date, now: datetime) -> bool:
    """JSON を作ってからの経過が、その夜の予報の区分の雲量の保存の期限以内か(区分が分からなければ短いほう)。"""
    from grid_cache import CACHE_TTL_SEC
    from cloud_forecast import ECMWF_MODEL, MSM_MODEL
    try:
        made = datetime.fromisoformat(data["generated_at"])
    except (KeyError, TypeError, ValueError):
        return False
    if made.tzinfo is None:
        return False
    ttl = {"MSM": CACHE_TTL_SEC[MSM_MODEL], "ECMWF": CACHE_TTL_SEC[ECMWF_MODEL]}.get(
        regime_of(data, night) or "", min(CACHE_TTL_SEC.values()))
    age = (now - made).total_seconds()
    return 0 <= age <= ttl


def assess(data: dict | None, night: date, now: datetime) -> tuple[str, str | None]:
    """(判定, 理由の1文 または None)。data が None なら保存が無い。"""
    if data is None:
        return NEED_EXPLORE, None
    label = run_label(data, now)
    th = data.get("thresholds") or {}
    top, scan_n = th.get("num_candidate_nights"), th.get("num_nights_to_scan")
    d = md(night)
    bare = f"{label}は {d} の夜を調べていません。"
    fresh = is_fresh(data, night, now)

    req = _find(data.get("requested_nights"), night)
    scan = _find(data.get("scanned_nights"), night)
    not_sel = (req or scan or {}).get("not_selected_reason")
    selected = (req or scan or {}).get("selected")
    why_not = NOT_SELECTED.get(not_sel or "")
    if why_not and "{top}" in why_not and not top:
        why_not = None                       # 上位の夜の数が分からないときは理由を作らない

    if req is not None:                      # 聞かれた夜として調べた結果を先に見る(上位に入らなくても雲を調べてある)
        kind = req.get("window_kind")
        if kind in ("moon_free", "dark"):
            verdict = USE if fresh else NEED_EXPLORE
            if selected:
                return verdict, None
            if why_not:
                return verdict, f"{d} の夜は{why_not.format(top=top)}っていませんが、聞かれた夜として雲を調べてあります。"
            return verdict, None
        code = req.get("none_reason")
        part = NONE_REASON.get(code or "")
        if part and "{scan}" in part:
            part = part.format(scan=scan_n) if scan_n else None
        if part:
            verdict = CANNOT if code in PERMANENT and fresh else NEED_EXPLORE
            return verdict, f"{label}では、{d} の夜は{part}、雲を調べていません。"
        return NEED_EXPLORE, bare

    if scan is not None:
        if selected:
            verdict = USE if fresh else NEED_EXPLORE
            if not _has_candidates(data, night):
                return verdict, f"{label}では、{d} の夜は候補の夜でしたが、条件を通った地点はありませんでした。"
            return verdict, None
        if why_not:
            verdict = CANNOT if not_sel in PERMANENT and fresh else NEED_EXPLORE
            return verdict, f"{label}では、{d} の夜は{why_not.format(top=top)}らず、雲を調べていません。"
        return NEED_EXPLORE, bare
    return NEED_EXPLORE, bare


def load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and str(data.get("schema", "")).startswith("hoshibiyori-explore/") else None


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description="保存した探索の JSON で、聞かれた夜に答えてよいかと、候補に無い理由の1文を出す(通信しない)")
    ap.add_argument("--night", required=True, type=date.fromisoformat, help="夜の始まりの日付(YYYY-MM-DD)")
    ap.add_argument("--target", choices=("milkyway", "stars"), default="milkyway")
    ap.add_argument("--json", type=Path, help=f"探索の JSON(既定: <データ領域>/{DEFAULT_JSON})")
    args = ap.parse_args(argv)
    path = args.json or (DATA_ROOT / DEFAULT_JSON.format(target=args.target))
    verdict, sentence = assess(load(path), args.night, now or datetime.now(JST))
    print(f"判定: {verdict}")
    print(f"理由: {sentence or 'なし'}")
    print(f"保存先: {path.resolve()}")
    return EXIT[verdict]


if __name__ == "__main__":
    sys.exit(main())
