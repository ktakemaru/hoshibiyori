"""1 つの夜を聞かれたときの星空レーダー(2026-12-12。利用者の決定 2026-12-11: 広く聞かれたら地図。場所を言わずに夜だけを
聞かれた質問も広い質問)。`scripts/asked_night.py --map-html <ファイル>` から呼ぶ。

- 地点: 保存した探索の JSON の、聞かれた夜の結果(`requested_nights[]` の `status == "passed"` を、近場の枠で選んだ一覧(near_quota.py)の順)。
  聞かれた夜の結果が無く、その夜が候補の夜(`finals`)にあれば、その夜の主な地点の finals を `rank` の順。
  上位 TOP_N 件を番号のピン(番号はその夜の順位 1, 2, …。答えの一覧の順と同じ。先の夜は下の雲で選んだ順)、残りの通った地点を星のマークにする。
- 雲: 星空レーダーと同じ(`report_map.night_cloud_best`。MSM の値がある時刻は MSM、無い時刻は ECMWF。いちばん晴れる続きの 3 時間)。
  MSM の範囲の外の夜(`forecast_regime == "ECMWF"`)は ECMWF だけで塗られ、「先の予報」の 1 行が出る(`report_map.FAR_NOTE`)。
  格子点は GridCloudCache から読む(探索が取った点は保存から。ほかは通信する)。
- 条件を通った地点が 0 の夜も、雲だけの地図を出す(「この夜は、条件を通った地点がありません。」)。
- 先の夜(2026-12-12 朝。利用者の決定): 地点の入るマスの雲(地図と同じ値)が「少ない」所だけから選ぶ(2026-12-12 昼から、
  「半分ほど」は足りなくても入れない。「多い」も入れない。pick_far_sites。レポートの先の夜と同じ決まり)。3 晩先までの夜は変えない。
  答えの一覧も、地図の番号と同じ地点・同じ順で書く(2026-12-12 昼。利用者の決定 2。render_page の order と、
  asked_night.py --map-html の「答えの一覧の順」の 1 行)。
- 点数・順位・候補に残す条件は変えない(JSON の値を並べるだけ)。
"""
from __future__ import annotations

import html
import math
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "step3_light_pollution", ROOT / "step5_cloud_forecast"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
import near_quota  # noqa: E402
import site_access  # noqa: E402
import report_map  # noqa: E402

TOP_N = 10                      # 番号のピンにする上位の数(レポートの一覧の件数 TOP_N_TIER2 と同じ)
TOKYO_LAT, TOKYO_LON = 35.681, 139.767   # generate_report.TOKYO_LAT・TOKYO_LON と同じ値(東京駅。tests/test_asked_night_map.py が照合)
PAGE_CSS = (":root{--text-muted:#5F5E5A;--border:#D3D1C7;--surface:#FFFFFF;--surface-alt:#F4F3EE;--accent:#2F5BD8;"
            "--accent-soft:rgba(47,91,216,.12)}body{font-family:system-ui,sans-serif;margin:0;color:#1F1E1D;background:#FAFAF7}"
            "main{max-width:520px;margin:0 auto;padding:14px}h1{font-size:1.15rem;margin:4px 0 6px}"
            ".lead{font-size:.85rem;color:var(--text-muted);margin:0 0 10px}")
WD = "月火水木金土日"
LEAD_NUMBERS = "番号はこの夜の順位です。"
# 2026-12-12 朝: 先の夜を雲で選んだときの 1 行。2026-12-12 昼(利用者の決定 2): 答えの一覧も地図の番号の順で書くので、そう言う
FAR_LEAD = "先の夜なので、雲が少ない地点を順位の順に選んで、1 から番号を付けています(答えの一覧も、この番号の順です)。"


def _dt(s):
    try:
        return datetime.fromisoformat(s) if s else None
    except (TypeError, ValueError):
        return None


def _range(a, b) -> str:
    if a is None or b is None:
        return "—"
    return f"{a:%H:%M}〜{b:%H:%M}" + ("" if a.date() == b.date() else "(翌)")


def _km(lat, lon) -> float:
    return report_map.km(TOKYO_LAT, TOKYO_LON, lat, lon)


def _alr(alr, rank) -> str:
    from lp_source import describe_alr
    return describe_alr(alr, rank)


def _find(items, night: date):
    for x in items or []:
        if isinstance(x, dict) and x.get("night_date") == night.isoformat():
            return x
    return None


def night_sites(data: dict, night: date):
    """→ (並べた地点 [{"name","muni","lat","lon","start","end","hours","obstruction","alr","rank_pct"}], 夜の情報 dict, 出どころ)。
    聞かれた夜の結果が無く、候補の夜でもなければ (None, None, None)。"""
    index = {s.get("site_id"): s for s in data.get("site_index") or [] if isinstance(s, dict)}
    req = _find(data.get("requested_nights"), night)
    if req is not None:
        passed = [s for s in req.get("sites") or [] if isinstance(s, dict) and s.get("status") == "passed"]
        passed.sort(key=lambda s: (s.get("night_rank") is None, s.get("night_rank") or 0))
        out = []
        for s in passed:
            meta = index.get(s.get("site_id")) or {}
            if meta.get("lat") is None or meta.get("lon") is None:
                continue
            out.append({"name": s.get("site_name") or meta.get("name"), "muni": s.get("municipality") or meta.get("municipality", ""),
                        "lat": meta["lat"], "lon": meta["lon"], "start": _dt(s.get("clear_start")), "end": _dt(s.get("clear_end")),
                        "hours": s.get("clear_hours"), "obstruction": s.get("mean_obstruction"),
                        "alr": s.get("alr"), "rank_pct": s.get("alr_rank_pct"), "access": s.get("access"),
                        "site_note": s.get("site_note"), "position_note": s.get("position_note"), "night": night, "primary": s.get("group", "primary") == "primary"})
        return out, req, "requested_nights"
    # 候補の夜の finals は、主な地点(is_primary)だけ。rank は主な地点と参考の地点で別々に振られている(聞かれた夜の結果も主な地点だけ)
    finals = [f for f in data.get("finals") or [] if isinstance(f, dict) and f.get("night_date") == night.isoformat()
              and f.get("is_primary", True)]
    scan = _find(data.get("scanned_nights"), night)
    if not finals and not (scan and scan.get("selected")):
        return None, None, None
    finals.sort(key=lambda f: (f.get("rank") is None, f.get("rank") or 0))
    out = [{"name": f["site_name"], "muni": f.get("municipality", ""), "lat": f["site_lat"], "lon": f["site_lon"],
            "start": _dt(f.get("window_start")), "end": _dt(f.get("window_end")), "hours": f.get("clear_hours"),
            "obstruction": f.get("mean_obstruction"), "alr": f.get("alr"), "rank_pct": f.get("alr_rank_pct"),
            "access": f.get("access"), "site_note": f.get("site_note"),
            "position_note": f.get("position_note"), "night": night} for f in finals]
    info = dict(scan or {})
    info.setdefault("forecast_regime", info.get("regime"))
    return out, info, "finals"


def _info(s) -> str:
    hours = s["hours"]
    obs = s["obstruction"]
    return (f"見頃 {_range(s['start'], s['end'])}" + (f"(晴れ間 {hours:.1f} 時間)" if isinstance(hours, (int, float)) else "") + "。"
            + (f"視界遮蔽雲量 平均{obs:.0f}%。" if isinstance(obs, (int, float)) else "")
            + f"光害 {_alr(s['alr'], s['rank_pct'])}。{report_map.ORIGIN_NAME}から直線 {_km(s['lat'], s['lon']):.0f} km。"
            + site_access.notes_sentence(s.get("access"), s.get("night"), s.get("site_note"), s.get("position_note")))


def listed_and_others(sites, night: date, top: int = TOP_N):
    """並べた地点 → (番号のピン, {夜: ほかの通った地点})。番号は 1 から(その夜の順位)。"""
    listed, others = [], []
    for i, s in enumerate(sites, 1):
        d = {"night": night, "name": s["name"], "muni": s["muni"], "lat": s["lat"], "lon": s["lon"], "info": _info(s),
             "hours": s["hours"] if isinstance(s["hours"], (int, float)) else None}
        if i <= top:
            listed.append(dict(d, n=i))
        else:
            others.append(dict(d, n=0))
    return listed, {night: others}


def night_window(info: dict):
    a, b = _dt((info or {}).get("window_start")), _dt((info or {}).get("window_end"))
    return (a, b) if a is not None and b is not None else None


def fetch_cloud(listed, origin, night: date, window, cache, stop_errors=()):
    """星空レーダーと同じ雲(night_cloud_best)。cache: GridCloudCache の代わり(get_hourly)。"""
    from cloud_forecast import ECMWF_MAX_FORECAST_DAYS, ECMWF_MODEL, MSM_MAX_FORECAST_DAYS, MSM_MODEL
    from elevation_cloud import level_hourly_vars
    keep, _ = report_map.fit_sites(listed, origin)
    variables = level_hourly_vars()
    return report_map.night_cloud_best(
        lambda lat, lon: cache.get_hourly(lat, lon, ECMWF_MODEL, ECMWF_MAX_FORECAST_DAYS, variables),
        lambda lat, lon: cache.get_hourly(lat, lon, MSM_MODEL, MSM_MAX_FORECAST_DAYS, variables),
        [report_map.frame_for(keep, origin)], {night.isoformat(): window}, stop_errors=stop_errors,
        call_count=lambda: getattr(cache, "call_count", 0))


def near_first(sites):
    """並べた地点 → 近場の枠で選んだ一覧(near_quota.py。主な地点だけ)を先に、ほかの地点をそのまま後ろに(2026-12-17)。地図の番号 = 答えの一覧の順。"""
    main = [s for s in sites if s.get("primary", True)]
    chosen, _ = near_quota.pick(main, lambda s: near_quota.is_near(s["lat"], s["lon"], s["name"], s["muni"]))
    ids = {id(s) for s in chosen}
    return chosen + [s for s in sites if id(s) not in ids]


def pick_far_sites(sites, night: date, window, cache, stop_errors=()):
    """先の夜(ECMWF の夜)の地点を、地図と同じ雲で選ぶ(2026-12-12 朝。利用者の決定。レポートの night_tops と同じ決まり)。
    並びはそのままで、地点の入るマスの雲が「少ない」所だけを TOP_N 件まで(report_map.pick_by_cloud。2026-12-12 昼から「半分ほど」は
    入れない)。「半分ほど」「多い」と値の無いマスの地点は入れない。「少ない」が無ければ 0 件。
    → (並べた地点(選んだ地点 + 雲の条件を通ったほかの地点), {地点の名前: (段階, 値)}, 画面の 1 行, 雲で選んだか)。
    その夜のマスの値が 1 つも取れなければ、今までと同じ(sites のまま、{}, …, False)。"""
    from cloud_forecast import ECMWF_MAX_FORECAST_DAYS, ECMWF_MODEL, MSM_MAX_FORECAST_DAYS, MSM_MODEL
    from elevation_cloud import level_hourly_vars
    variables = level_hourly_vars()
    cells = {report_map.cell_id(s["lat"], s["lon"]) for s in sites}
    cloud = report_map.cells_cloud(
        lambda lat, lon: cache.get_hourly(lat, lon, ECMWF_MODEL, ECMWF_MAX_FORECAST_DAYS, variables),
        lambda lat, lon: cache.get_hourly(lat, lon, MSM_MODEL, MSM_MAX_FORECAST_DAYS, variables),
        cells, {night.isoformat(): window}, stop_errors=stop_errors, call_count=lambda: getattr(cache, "call_count", 0))
    vals = ((cloud or {}).get("nights") or {}).get(night.isoformat()) or {}
    if not vals:
        return sites, {}, (report_map.cloud_summary_line(cloud, len(cells)) if cloud else ""), False
    value = lambda s: vals.get(report_map.cell_id(s["lat"], s["lon"]))  # noqa: E731
    level = lambda s: report_map.cloud_level(value(s))  # noqa: E731
    few, _ = report_map.pick_by_cloud(sites, level, len(sites))
    few = near_first(few)                  # 雲が少ない地点の中で、近場の枠(2026-12-17)
    chosen, rest = few[:TOP_N], few[TOP_N:]
    return (chosen + rest, {s["name"]: (level(s), value(s)) for s in chosen + rest}, report_map.cloud_summary_line(cloud, len(cells)),
            True)


def render_page(data: dict, night: date, cache, stop_errors=(), order: dict | None = None) -> tuple[str | None, str]:
    """→ (HTML, 画面の 1 行)。この夜の結果が JSON に無ければ (None, 理由)。
    order(2026-12-12 昼): dict を渡すと、先の夜を雲で選んだときだけ、order["names"] に地図の番号の順の地点の名前を入れる
    (答えの一覧の順。0 件なら [])。雲で選んでいない夜(3 晩先まで・雲の値が取れなかった夜)は何も入れない(答えの一覧は list_rank の順)。"""
    sites, info, src = night_sites(data, night)
    if sites is None:
        return None, f"地図: 作っていません({night.month}/{night.day} の夜の結果が、この探索の保存にありません)"
    window = night_window(info)
    if window is None:
        return None, f"地図: 作っていません({night.month}/{night.day} の夜は、暗い時間帯がありません)"
    origin = {"name": report_map.ORIGIN_NAME, "lat": TOKYO_LAT, "lon": TOKYO_LON}
    far = {night} if (info.get("forecast_regime") == "ECMWF") else set()
    levels, pick_line, by_cloud = {}, "", False
    if far:                     # 2026-12-12 朝: 先の夜は、地図と同じ雲で選ぶ(3 晩先までの夜は変えない)
        sites, levels, pick_line, by_cloud = pick_far_sites(sites, night, window, cache, stop_errors)
    if not by_cloud:
        sites = near_first(sites)
    listed, others = listed_and_others(sites, night)
    if by_cloud and order is not None:
        order["names"] = [d["name"] for d in sorted(listed, key=lambda d: d["n"])]
    for d in listed + others[night]:
        if d["name"] in levels:
            _, v = levels[d["name"]]
            d["info"] += f"{report_map.FAR_PICK_TEXT}(地図の雲 約{v:.0f}%)。"
    cloud = fetch_cloud(listed, origin, night, window, cache, stop_errors)
    part = report_map.render("night", listed, others, cloud, origin, nights=[night], far=far, fit=True)
    made = (data.get("generated_at") or "")[:16].replace("T", " ")
    title = f"{night.month}/{night.day}({WD[night.weekday()]})の夜の{report_map.NAME}"
    page = (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>'
            f"<style>{PAGE_CSS}</style></head><body><main><h1>{html.escape(title)}</h1>"
            f'<p class="lead">ホシビヨリの探索(作成 {html.escape(made)} JST)から作成。{FAR_LEAD if by_cloud else LEAD_NUMBERS}</p>'
            f"{part}</main></body></html>\n")
    return page, (pick_line + "\n" if pick_line else "") + report_map.summary_line(cloud)
