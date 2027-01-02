"""探索結果の JSON 出力(`explore_hoshibiyori.py --json-out`、スキーマ `hoshibiyori-explore/1`)。2026-11-16 追加。

ビヨリコンシェルなど、ほかのプログラムが探索結果を機械的に読めるようにするための出力。
組み立て(`build_explore_json`)は通信も天文計算もしない純粋な関数で、探索が作った候補・夜・取得の集計を受け取る。
探索の既定の動き(画面の出力・順位・終了コード)はこのモジュールでは変えない。

- 時刻は ISO 8601・オフセットつき。時差の情報を持たない datetime(探索では作られない)は推測で日本時間とせず null にする。
- 欠損・NaN・Infinity は null。数値は丸めない(画面の表示用の丸めは持ち込まない)。
- 候補は全件(画面の上位N件で切らない)。並びと順位は画面と同じ(主要候補→参考候補、それぞれ順位キーの降順)。
- 失敗セルの座標は入れない(件数と理由の種類だけ)。
"""
from __future__ import annotations

import dataclasses
import json
import math
import os
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

import site_access

SCHEMA = "hoshibiyori-explore/1"
JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
PLUGIN_JSON = ROOT / ".claude-plugin" / "plugin.json"

NOTES = [
    "スコアは近日中(finals)と見込み(outlooks)で式が違い、絶対値を比べられません。",
    "光害の ALR は日本で未較正の相対指数です。lp_index は内部値で、表示用ではありません。",
    "outlooks の雲量は数値スコアに使っていません(clear_sky_pct は参考値)。",
]
# 星空・星座モード(--target stars)のときだけ NOTES の後ろに足す。このモードは score を順位に使わない(score は null で出す)。
STARS_NOTE = "星空・星座モードでは score を使いません(順位は rank を見てください)。"
# scanned_nights(走査した全部の夜)の注記。いつも NOTES の後ろ(STARS_NOTE の前)に足す。2026-11-16。
SCANNED_NOTE = "scanned_nights は走査した全部の夜です。selected が false の夜は、not_selected_reason の理由で候補から外れています。"

# 聞かれた夜(--nights)を付けたときだけ足す注記。2026-11-24。
REQUESTED_NOTE = ("requested_nights は --nights で指定した夜です。候補(finals・outlooks)とは別で、score は出しません。"
                  "雲量はこの回に取った分だけを使い、status が not_examined の地点は調べていません(条件を通らなかったのではありません)。"
                  "forecast_regime が ECMWF の夜の雲量は目安です。"
                  "window_kind が dark の夜の passed は、月を条件にしていません(月の無い時間帯が無いか短いため、暗い時間帯ぜんぶで調べています)。"
                  "night_rank はその夜の中の順位です。星空・星座モードはどの夜も outlooks と同じ「光害(ALR)が小さい→月の影響が小さい時間が長い順」"
                  "(予報が MSM の夜の finals とは並びが違うことがあります)、天の川モードはスコア順(予報が MSM の夜は finals、ECMWF の夜は outlooks の式)です。")


# 見どころ(highlights)の目安の基準(2026-11-27)。コンシェルがそのまま文に使える短い語
HIGHLIGHTS_BASIS_TEXT = "基準の地点・平らな地平線の目安(地形・雲は見ていない)"
SHOWER_ZHR_NOTE = "例年の目安(理想の条件での1時間あたりの出現数。その年の予報ではない)"
SHOWER_JAPAN_NOTE = "日本付近で、極大のときに、5.5等星まで見える暗い空で見た場合の1時間あたりの数の目安(街明かりの中や極大を外れた夜は、数分の1以下になることがある)"
HIGHLIGHTS_NOTE = ("highlights はレポートの「この時期の見どころ」と同じ値です(sky_highlights.build)。基準の地点・平らな地平線の目安で、"
                   "地形・雲は見ていません。by_night は走査した夜の日付で引き、暗い時間帯が無い夜は null、走査した夜の外の夜はキーがありません。"
                   "時刻は丸めていません(レポートは30分単位に丸めて表示)。coordinates_unverified が true の対象は座標を星表と照らしていません。")


def calendar_record(highlights: dict) -> dict:
    """夜空の暦(sky_highlights.night_calendar)を JSON の形にする(2026-12-16)。値はそのまま。出現数の言い方と放射点の高度の基準を添える。"""
    out = {}
    for d, g in (highlights.get("calendar") or {}).items():
        out[json_value(d)] = None if g is None else json_value(g) | {"showers": [
            json_value(s) | {"kind": "流星群", "zhr_note": SHOWER_ZHR_NOTE, "japan_hourly_note": SHOWER_JAPAN_NOTE,
                               "radiant_min_alt_deg": json_value(highlights["radiant_min_alt_deg"])}
            for s in g["showers"]]}
    return out


def highlights_record(highlights: dict | None) -> dict | None:
    """見どころの値(explore の _explore が sky_highlights で作ったもの)を JSON の形にする。無ければ None。

    中身は sky_highlights.build と upcoming_showers の値をそのまま(項目の追加だけ)。流星群は夜によらないので1回だけ持ち、
    夜ごとの値(by_night)は時間帯(slots)と今夜は見えない対象(not_visible)だけにする(同じ中身を2回持たない)。
    冬の天の川の帯は scanned_nights[].winter_milky_way にある。"""
    if highlights is None:
        return None
    ref = highlights["reference_site"]
    showers = []
    for sh in highlights["showers"]:
        rec = {"id": sh["id"], "name": sh["name"], "kind": "流星群", "peak_time": json_value(sh["peak_time"]),
               "zhr": json_value(sh["zhr"]), "zhr_note": SHOWER_ZHR_NOTE, "caveat": sh["caveat"], "source": sh["source"],
               "japan_peak_hourly": json_value(sh["japan_peak_hourly"]), "japan_hourly_text": sh["japan_hourly_text"], "japan_hourly_note": SHOWER_JAPAN_NOTE,
               "night_date": json_value(sh["night_date"]),
               "radiant_min_alt_deg": json_value(highlights["radiant_min_alt_deg"]),
               "radiant_start": json_value(sh["radiant_start"]), "radiant_end": json_value(sh["radiant_end"]),
               "moon_up_intervals": json_value(sh["moon_up_intervals"]),
               "moon_illuminated_fraction": json_value(sh["moon_illuminated_fraction"])}
        showers.append(rec)
    by_night = {}
    for d, g in highlights["by_night"].items():
        by_night[json_value(d)] = None if g is None else {
            "night_date": json_value(g["night_date"]),
            "slots": _blank_kind_to_null(json_value(g["slots"])),
            "not_visible": _blank_kind_to_null(json_value(g["not_visible"])),
        }
    return {
        "basis": {"text": HIGHLIGHTS_BASIS_TEXT,
                  "reference_site": {"name": ref.get("name"), "lat": json_value(ref.get("lat")), "lon": json_value(ref.get("lon"))},
                  "flat_horizon": True, "terrain": False, "clouds": False,
                  "min_alt_deg": json_value(highlights["min_alt_deg"]),
                  "max_items_per_slot": highlights["max_items_per_slot"]},
        "computed_at": json_value(highlights["computed_at"]),
        "showers": showers,
        "by_night": by_night,
        "calendar": calendar_record(highlights),
    }


def _blank_kind_to_null(value):
    """種類(kind・kinds)が空の文字列の対象(targets.json に種類を書いていない従来からの対象)は null にする(推測で埋めない)。"""
    if isinstance(value, list):
        return [_blank_kind_to_null(v) for v in value]
    if isinstance(value, dict):
        out = {k: _blank_kind_to_null(v) for k, v in value.items()}
        if out.get("kind") == "":
            out["kind"] = None
        if isinstance(out.get("kinds"), list):
            out["kinds"] = [k if k != "" else None for k in out["kinds"]]
        return out
    return value


def site_index_records(sites: Iterable[dict], is_primary: Callable[[str], bool]) -> list[dict]:
    """全地点の一覧(候補に入らなかった地点も入る)。label は見分けるための言い方(名前(市町村)。それでも重なるときはIDを添える)。"""
    sites = list(sites)
    plain = [f"{s['name']}({s['municipality']})" for s in sites]
    counts: dict[str, int] = {}
    for p in plain:
        counts[p] = counts.get(p, 0) + 1
    out = []
    for s, p in zip(sites, plain):
        primary = bool(is_primary(s["origin"]))
        out.append({
            "site_id": s.get("id"), "name": s["name"],
            "label": p if counts[p] == 1 else f"{s['name']}({s['municipality']}・{s.get('id')})",
            "municipality": s["municipality"], "lat": json_value(s["lat"]), "lon": json_value(s["lon"]),
            "is_primary": primary, "group": "primary" if primary else "reference",
            "requires_lift_access": bool(s.get("requires_lift_access", False)),
            "origin": s["origin"],      # 2026-11-27: 地点の出どころ(候補の origin と同じ値)
            "access": s.get("access"),  # 2026-12-16: 行き方の区分(site_access.py。分かっていない地点は null)
            "site_note": s.get("site_note"),    # 2026-12-17: 地点ごとの注意の文(無ければ null)
            "position_note": s.get("position_note"),    # 2027-01-02: 位置が確かでない印(無ければ null)
            "hide_in_winter": bool(s.get("hide_in_winter")),    # 2026-12-17: 冬山の月の夜は一覧に出さない地点か
            "closed_period": s.get("closed_period"),    # 2026-12-17: 道路・乗り物が止まる期間(その夜は一覧に出さない。無ければ null)
            "lodging_closed": s.get("lodging_closed"),    # 2027-01-02: 宿が休みの期間の list(その夜は一覧に出さない。無ければ null)
        })
    return out


def scanned_night_records(scanned: Iterable, selected_dates: Iterable[date], msm_dates: Iterable[date],
                          winter_bands: dict | None = None) -> list[dict]:
    """走査した全部の夜((NightCandidate, 理由のコード or None) の並び、日付順)を JSON の値にする。

    selected は「候補の夜(nights)に入ったか」で、nights の日付の集合から決める(並べ替えを繰り返さない)。
    regime は選ばれた夜だけ MSM / ECMWF、選ばれていない夜は null。not_selected_reason は選ばれた夜では null。
    理由が None なのに nights に入っていない夜は、上位N夜の切り捨て(not_in_top_n)として扱う。
    winter_bands(日付 → winter_milkyway.night_band の値)があれば winter_milky_way を足す(暗い時間帯が無い夜は null)。"""
    chosen = set(selected_dates)
    msm = set(msm_dates)
    out = []
    for n, reason in scanned:
        rec = dataclass_record(n)
        selected = n.night_date in chosen
        rec["selected"] = selected
        rec["regime"] = ("MSM" if n.night_date in msm else "ECMWF") if selected else None
        rec["not_selected_reason"] = None if selected else (reason or "not_in_top_n")
        if winter_bands is not None:
            rec["winter_milky_way"] = json_value(winter_bands.get(n.night_date))
        out.append(rec)
    return out


def json_value(v):
    """JSON に入れる値へ変換する。datetime はオフセットつきの ISO 8601(naive は null)、date は YYYY-MM-DD、
    NaN・Infinity は null。それ以外の数値・文字列・真偽値・None はそのまま。"""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, datetime):
        if v.tzinfo is None or v.utcoffset() is None:
            return None
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, int):
        return v
    if isinstance(v, dict):
        return {str(k): json_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [json_value(x) for x in v]
    # numpy の数値など(float() にできるもの)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f if math.isfinite(f) else None


def dataclass_record(obj) -> dict:
    """データクラスの全項目を、定義の順で JSON の値にする。"""
    return {f.name: json_value(getattr(obj, f.name)) for f in dataclasses.fields(obj)}


def ranked_records(items: Iterable, rank_key: Callable, is_primary: Callable[[str], bool], score_kind: str,
                   score_unused: bool = False) -> list[dict]:
    """画面(print_final_report / print_outlook_report)と同じ並び: 主要候補を順位キーの降順、続いて参考候補を同じく降順。
    順位(rank)は各グループの中で1から(画面の「[N位]」と同じ)。
    score_unused が真(星空・星座モード)なら score を null にする(並び・順位は変えない)。"""
    out: list[dict] = []
    for group, primary, i, x in ranked_groups(items, rank_key, is_primary):
        rec = dataclass_record(x)
        if score_unused:
            rec["score"] = None
        rec["winter_note"] = site_access.winter_note(getattr(x, "access", None), x.night_date)     # 冬山の注意(2026-12-17)
        rec["score_kind"] = score_kind
        rec["is_primary"] = primary
        rec["group"] = group
        rec["rank"] = i
        out.append(rec)
    return out


def ranked_groups(items: Iterable, rank_key: Callable, is_primary: Callable[[str], bool]) -> list[tuple]:
    """(group, is_primary, rank, item) の並び。主要候補を順位キーの降順、続いて参考候補を同じく降順。順位は各グループの中で1から。
    同じキーどうしは元の並びのまま(安定な並べ替え)。ranked_records(finals・outlooks)と、聞かれた夜の night_rank が使う
    (2026-11-27、並べ方を1か所にするため ranked_records から分けた)。"""
    items = list(items)
    out: list[tuple] = []
    for group, primary in (("primary", True), ("reference", False)):
        members = sorted((x for x in items if bool(is_primary(x.origin)) == primary), key=rank_key, reverse=True)
        out.extend((group, primary, i, x) for i, x in enumerate(members, 1))
    return out


def reason_kind(reason: str | None) -> str:
    """失敗の理由から種類だけを取り出す(本文・URL・座標を入れないため、最初の「:」より前だけを使う)。"""
    if not reason:
        return "unknown"
    return reason.split(":", 1)[0].strip() or "unknown"


def fetch_record(summary, failures: Iterable) -> dict:
    """grid_cache.FetchSummary と失敗セルの一覧から、取得の結果を作る(座標は入れない)。"""
    kinds: dict[str, int] = {}
    for f in failures:
        k = reason_kind(getattr(f, "reason", None))
        kinds[k] = kinds.get(k, 0) + 1
    return {
        "status": summary.status,
        "total_cells": summary.total_cells,
        "failed_cells": summary.failed,
        "failed_rate": json_value(float(summary.failed_rate)),
        "cache_hits": summary.cache_hits,
        "api_calls": summary.api_calls,
        "rate_limited": bool(summary.rate_limited),
        "retries": summary.retries,
        "failure_reasons": {k: kinds[k] for k in sorted(kinds)},
        "oldest_fetched_at": fetched_at_iso(getattr(summary, "oldest_fetched_at", None)),
    }


JST = timezone(timedelta(hours=9))


def fetched_at_iso(ts) -> str | None:
    """取得の時刻(UNIX 秒)→ 日本時間の ISO 8601(秒まで)。無ければ None(2026-12-07)。"""
    if ts is None:
        return None
    return datetime.fromtimestamp(float(ts), JST).replace(microsecond=0).isoformat()


def build_explore_json(*, generated_at: datetime, version: str | None, commit: str | None, dirty: bool | None,
                       target: str, astro_grid: str, thresholds: dict, reference_site: dict | None,
                       nights: list, msm_dates: Iterable[date], finals: list, outlooks: list,
                       final_rank_key: Callable, outlook_rank_key: Callable, is_primary: Callable[[str], bool],
                       fetch_summary, fetch_failures: Iterable, sites: dict,
                       scanned_nights: Iterable, site_index: Iterable[dict] = (),
                       requested_nights: list[dict] | None = None, winter_bands: dict | None = None,
                       highlights: dict | None = None) -> dict:
    """探索結果の JSON(dict)を組み立てる。通信・天文計算・ファイルの読み書きはしない。

    final_rank_key / outlook_rank_key は1引数の関数(target を束ねたもの)。msm_dates は精密予報(MSM)側の夜の日付。
    scanned_nights(走査した全部の夜。stage1_moon_filter の scan_out)は必須(スキーマの required、2026-11-16)。
    None なら ValueError(集めていないのに「0夜」と書かないため)。キー scanned_nights は nights の直後に置き、
    注記 SCANNED_NOTE をいつも足す。site_index は全地点(load_candidate_sites の形)。
    requested_nights は --nights の結果で、None(指定なし)ならキーも注記も出さない。
    """
    if scanned_nights is None:
        raise ValueError("scanned_nights は必須です(_explore を collect_scan=True で呼んでください)")
    msm_dates = list(msm_dates)
    msm = set(msm_dates)
    stars = target == "stars"
    night_records = []
    for n in nights:
        rec = dataclass_record(n)
        rec["regime"] = "MSM" if n.night_date in msm else "ECMWF"
        night_records.append(rec)
    ref = None
    if reference_site is not None:
        ref = {"name": reference_site.get("name"), "lat": json_value(reference_site.get("lat")),
               "lon": json_value(reference_site.get("lon"))}
    doc = {
        "schema": SCHEMA,
        "generated_at": json_value(generated_at),
        "version": version,
        "commit": commit,
        "dirty": dirty,
        "target": target,
        "astro_grid": astro_grid,
        "thresholds": {k: json_value(v) for k, v in thresholds.items()},
        "reference_site": ref,
        "sites": {k: json_value(v) for k, v in sites.items()},
        "site_index": site_index_records(site_index, is_primary),
        "nights": night_records,
        "scanned_nights": scanned_night_records(scanned_nights, [n.night_date for n in nights], msm_dates, winter_bands),
        "finals": ranked_records(finals, final_rank_key, is_primary, "final", score_unused=stars),
        "outlooks": ranked_records(outlooks, outlook_rank_key, is_primary, "outlook", score_unused=stars),
        "highlights": highlights_record(highlights),     # 2026-11-27。無ければ null
        "fetch": fetch_record(fetch_summary, fetch_failures),
        "notes": list(NOTES) + [SCANNED_NOTE] + ([STARS_NOTE] if stars else []),
    }
    if highlights is not None:
        doc["notes"].append(HIGHLIGHTS_NOTE)
    if requested_nights is not None:
        doc["requested_nights"] = json_value(requested_nights)
        doc["notes"].append(REQUESTED_NOTE)
    return doc


def dumps(doc: dict) -> str:
    """決まった形の文字列にする(同じ入力なら同じ出力)。NaN・Infinity が残っていれば ValueError。"""
    return json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write_json_atomic(path: str | Path, doc: dict) -> Path:
    """同じフォルダの一時ファイルに書いてから置き換える(途中で止まっても壊れた JSON を残さない)。
    親フォルダが無ければ作る。UTF-8(BOM なし)。"""
    path = Path(path)
    data = dumps(doc).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def plugin_version(path: Path = PLUGIN_JSON) -> str | None:
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return v if isinstance(v, str) else None


def git_state(root: Path = ROOT) -> tuple[str | None, bool | None]:
    """(commit, dirty)。git が無い・リポジトリでないなら (None, None)。シェルを介さず引数の配列で呼ぶ。
    dirty は追跡しているファイルの変更の有無(追跡していないファイルは数えない)。"""
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, None
    commit = r.stdout.strip() if r.returncode == 0 else ""
    if not commit:
        return None, None
    try:
        s = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return commit, None
    dirty = bool(s.stdout.strip()) if s.returncode == 0 else None
    return commit, dirty
