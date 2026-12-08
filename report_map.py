"""レポートの地図「星空レーダー」(呼び名は利用者の決定 2026-12-08)。generate_report.py --map real を付けたときだけ使う(2026-12-09)。

気軽コース・硬派コースの候補の一覧の横の図(map-panel の中)を、海岸線つきの地図に替える。カード・表・数値は変えない。
- night_cloud(...): 地図の全面の夜の雲(ECMWF IFS 0.25 度の全部の層の雲量 cloud_cover を、その夜の暗い時間帯で平均)。
  GridCloudCache は呼ぶだけ(探索と同じモデル・日数・変数の並びで呼ぶので、探索が取ったマスはそのまま使われる)。
- render(...): 1 つで完結した HTML の部品(図・夜のボタン・つまみ・押したときの文・凡例。外のファイルを読まない)。
描く部分は biyori_map(ビヨリコンシェルの地図の写し。ヤマビヨリの写しと同じ中身)。説明は docs/report-map.md。
標準ライブラリだけ。render は通信しない・同じ入力なら同じ出力。
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta
from html import escape

from biyori_map import base as B

NAME = "星空レーダー"                                   # 地図の呼び名(利用者の決定 2026-12-08。ヤマビヨリは「登山レーダー」、コンシェルは「週末レーダー」)
TAGLINE = "予報から、星空の見える場所を探す地図です。"  # 「レーダー」が今の観測と読まれないように、名前のすぐ下に出す
ORIGIN_NAME = "東京駅"                                 # 出発地(座標は generate_report.py の TOKYO_LAT・TOKYO_LON)
RINGS_KM = (100, 200)                                  # 出発地からの輪(直線距離)
ALT_MIN_KM = 10.0                                      # だめだった時の代わり: この距離以上離れた地点から(同じ空にならないよう。仮置き)
ALT_COUNT = 3                                          # だめだった時の代わり: 近い順にこの数(仮置き)
PIN_R, OTHER_R = 9.5, 5.5                              # 番号のピン・ほかの主な地点(星のマーク)の半径
PIN_GAP_PX = 19.0                                      # 近すぎるピンを離す間(中心の間)
MARGIN_PX = 10.0                                       # 枠の内側のゆとり(ピンの半径 + 0.5)
START_TIER = 2                                         # つまみの最初の位置(1 = 一覧の地点だけ、2 = ほかの主な地点も)
NIGHT, YELLOW, PICKED, ALT_INK = "#26215C", "#F6C945", "#E0562B", "#2C2C2A"
WD = "月火水木金土日"

CLOUD_VARIABLE = "cloud_cover"                         # 全部の層の雲量(星を隠す雲)
CLOUD_TEXT = ("雲の色は、全部の層の雲量の予報を、夜の暗い時間帯で平均したものです(0.25 度のマスごと。ECMWF)。"
              "雲は予報です(今の観測ではありません)。地点ごとの視界遮蔽雲量とは別の値です。")
CLOUD_PARTIAL = "雲の値を取れなかったマスがあります(斜線)。"
CLOUD_NIGHT_NONE = "この夜は、雲の値がありません(斜線)。"
CLOUD_NONE = "雲の値を取れなかったため、雲は出していません。"
TIER_TEXT = ("", "一覧の地点だけ", "その夜に条件を通った、ほかの主な地点も")
HINT = "地点を押すと、予報と、近くの代わりの候補が出ます。"


def km(lat1, lon1, lat2, lon2):
    """2 点の間の直線距離(km。generate_report.haversine_km と同じ式)。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def frame_for(sites, origin):
    """地図の枠: 一覧の地点と出発地が全部入る枠(計算で決める)。sites・origin は lat・lon を持つ dict。"""
    return B.Frame([(s["lat"], s["lon"]) for s in sites] + [(origin["lat"], origin["lon"])], margin=MARGIN_PX)


# ---- 夜の雲(全面) ----

def corner_points(frames, cell=B.CELL_DEG):
    """枠にかかるマスの、四隅の格子点の全部 → [(緯度の番号 j, 経度の番号 i)](決まった順)。
    ECMWF の格子点は 0.25 度の倍数の所にあり、マス(B.frame_cells。0.25 度で切り捨てた番号)の四隅に当たる。"""
    pts = set()
    for fr in frames:
        for c in B.frame_cells(fr, cell):
            j, i = (int(v) for v in c["id"][1:].split("_"))
            pts.update({(j, i), (j + 1, i), (j, i + 1), (j + 1, i + 1)})
    return sorted(pts)


def point_means(hourly, windows, variable=CLOUD_VARIABLE):
    """1 つの格子点の 1 時間ごとの値 → {夜の日付: 暗い時間帯の平均}。windows: {夜の日付: (始まり, 終わり)}(JST)。
    時刻は始まりの時(分を切り捨て)から終わりまで 1 時間ごと(elevation_cloud.get_level_cloud_forecast と同じ数え方)。
    値の欠けた時刻がある夜は入れない。"""
    times = (hourly or {}).get("time") or []
    values = (hourly or {}).get(variable) or []
    by_time = {}
    for t, v in zip(times, values):
        try:
            by_time[datetime.fromisoformat(t)] = v
        except (TypeError, ValueError):
            continue
    out = {}
    for night, (start, end) in windows.items():
        if start is None or end is None:
            continue
        t = start.replace(minute=0, second=0, microsecond=0, tzinfo=None)
        last = end.replace(tzinfo=None)
        vs = []
        while t <= last:
            vs.append(by_time.get(t))
            t += timedelta(hours=1)
        if vs and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vs):
            out[night] = sum(vs) / len(vs)
    return out


def night_cloud(get_hourly, frames, windows, stop_errors=(), cell=B.CELL_DEG, clock=time.perf_counter):
    """地図の全面の夜の雲。get_hourly(緯度, 経度) は 1 つの格子点の 1 時間ごとの値(GridCloudCache.get_hourly を探索と同じ引数で包んだもの)。
    マスの値は、四隅の格子点の夜の平均を、さらに平均したもの(四隅のどれかが無いマスは値なし = 斜線)。
    stop_errors を受けたら、そこでやめる(残りの格子点は取りに行かない)。例外は外へ出さない(レポートの結果・終了コードを変えないため)。
    → {"status", "stopped", "points", "fetched", "seconds", "nights": {夜の日付: {マスの id: 雲量 %}}}"""
    pts = corner_points(frames, cell)
    t0 = clock()
    means, fetched, stopped = {}, 0, None
    for j, i in pts:
        try:
            hourly = get_hourly(round(j * cell, 6), round(i * cell, 6))
        except stop_errors as e:
            stopped = str(e)
            break
        if hourly is None:
            continue
        fetched += 1
        means[(j, i)] = point_means(hourly, windows)
    nights = {}
    for night in windows:
        vals = {}
        for fr in frames:
            for c in B.frame_cells(fr, cell):
                j, i = (int(v) for v in c["id"][1:].split("_"))
                corners = [means.get(p, {}).get(night) for p in ((j, i), (j + 1, i), (j, i + 1), (j + 1, i + 1))]
                if all(v is not None for v in corners):
                    vals[c["id"]] = round(sum(corners) / 4, 1)
        nights[night] = vals
    status = "ok" if pts and fetched == len(pts) else "partial" if fetched else "failed"
    return {"status": status, "stopped": stopped, "points": len(pts), "fetched": fetched,
            "seconds": clock() - t0, "nights": nights}


def summary_line(cloud, new_calls=None):
    """generate_report の最後に出す 1 行。"""
    text = (f"星空レーダーの雲(全部の層・{B.CELL_DEG} 度): 格子点 {cloud['points']} 点のうち {cloud['fetched']} 点を取得"
            f"(状態 {cloud['status']})")
    if new_calls is not None:
        text += f" / 新しく取った格子点 {new_calls} 点(通信 {new_calls} 回)"
    text += f" / {cloud['seconds']:.1f} 秒"
    if cloud.get("stopped"):
        text += f" / 途中でやめました: {cloud['stopped']}"
    return text


# ---- 地図 ----

def _md(d):
    """date → ("12/12", "土")。"""
    return f"{d.month}/{d.day}", WD[d.weekday()]


def night_sites(listed, others, fr, origin):
    """1 つの夜に置く地点 → [{"x", "y", "t", "n", "nm", "mu", "i", "h", "a"}](t=1 は一覧の番号のピン、t=2 はほかの主な地点)。
    一覧の地点は近すぎると押しにくいので離す(その夜の中で 1 回だけ)。ほかの主な地点は、枠の中のものだけ。
    a: だめだった時の代わり(その夜に条件を通った、地図に置いた地点のうち、ALT_MIN_KM 以上離れた近い順の ALT_COUNT か所。[番号, km])。"""
    ox, oy = fr.xy(origin["lat"], origin["lon"])
    ps = [dict(s, t=1) for s in listed]
    ps += [dict(s, t=2, n=0) for s in others if fr.inside(s["lat"], s["lon"], OTHER_R)]
    pos = [list(fr.xy(p["lat"], p["lon"])) for p in ps]
    pins = [pos[k] for k, p in enumerate(ps) if p["t"] == 1]
    B.spread(pins, [[ox, oy]], PIN_GAP_PX, (B.FX0 + MARGIN_PX, B.FX1 - MARGIN_PX, B.FY0 + MARGIN_PX, B.FY1 - MARGIN_PX))
    out = []
    for k, (p, (x, y)) in enumerate(zip(ps, pos)):
        alts = sorted((km(p["lat"], p["lon"], q["lat"], q["lon"]), j) for j, q in enumerate(ps) if j != k)
        out.append({"x": round(x, 1), "y": round(y, 1), "t": p["t"], "n": p.get("n", 0), "nm": p["name"], "mu": p.get("muni", ""),
                    "i": p["info"], "h": f"{p['hours']:.1f}", "a": [[j, round(d)] for d, j in alts if d >= ALT_MIN_KM][:ALT_COUNT]})
    return out


def _pin_svg(n):
    return (f'<circle r="{PIN_R}" fill="{NIGHT}" stroke="#fff" stroke-width="1.2"/>'
            f'<text y="3.7" text-anchor="middle" font-size="10.5" font-weight="700" fill="{YELLOW}">{n}</text>')


def _other_svg(rid):
    return f'<use href="#{rid}-st" transform="scale({OTHER_R / 12:.3f})"/>'


CSS = (
    ".hmap{width:100%;max-width:460px;margin:0 auto}"
    ".hmap-h{font-size:1rem;margin:0}.hmap-tag{font-size:.78rem;color:var(--text-muted);margin:0 0 6px}"
    ".hmap-chips{display:grid;grid-template-columns:repeat(var(--hmap-n,7),minmax(0,1fr));gap:4px;padding:2px 0 8px}"
    ".hmap-chip{font:inherit;color:inherit;border:1px solid var(--border);background:var(--surface);border-radius:10px;padding:5px 0;"
    "cursor:pointer;line-height:1.25;text-align:center;font-size:13px}"
    ".hmap-chip small,.hmap-chip span{display:block;font-size:11px;font-weight:400;color:var(--text-muted)}"
    '.hmap-chip[aria-pressed="true"]{border-color:var(--accent);background:var(--accent-soft);color:var(--accent);font-weight:700}'
    ".hmap-cnt{font-weight:700;margin:0 0 4px;font-size:.85rem}"
    ".hmap svg.hmap-svg{display:block;background:#fff;border-radius:10px;touch-action:manipulation}"
    ".hmap .mk{cursor:pointer}"
    '.hmap-svg[data-t="1"] .t2{display:none}.hmap-svg .mk.alt,.hmap-svg .mk.on{display:inline}'
    ".hmap-svg.nc .hmap-cw{display:none}"
    ".hmap-row{display:flex;align-items:center;gap:10px;margin:8px 0 0}.hmap-row input{flex:1;min-width:0}"
    ".hmap-sub{color:var(--text-muted);font-size:.75rem;margin:2px 0 6px}"
    ".hmap-info{min-height:4.2em;margin:8px 0;padding:8px 10px;background:var(--surface-alt);border-radius:8px;font-size:.82rem}"
    ".hmap-alts{margin-top:6px;display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center}"
    ".hmap-alts span{font-size:.75rem;color:var(--text-muted);width:100%}"
    ".hmap-altb{font:inherit;color:inherit;border:1px solid var(--border);background:var(--surface);border-radius:8px;padding:3px 8px;"
    "cursor:pointer;font-size:.78rem;text-align:left}"
    ".hmap-lg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:.75rem;color:var(--text-muted)}"
    ".hmap-lg span{display:inline-flex;align-items:center;gap:4px}"
    ".hmap-ck{display:inline-flex;align-items:center;gap:6px;margin:8px 0 2px;font-size:.8rem}"
) + B.CSS

JS = (
    "(function(){var root=document.getElementById('%ID%');if(!root)return;"
    "var D=JSON.parse(root.querySelector('.hmap-data').textContent);"
    "var svg=root.querySelector('.hmap-svg'),night=D.start,tier=D.tier,sel=-1;"
    "function q(s){return root.querySelector(s);}"
    "function esc(s){return String(s).replace(/[&<>\"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c];});}"
    "function mk(k){return svg.querySelector('g[data-n=\"'+night+'\"] .mk[data-k=\"'+k+'\"]');}"
    "function tiers(){svg.setAttribute('data-t',tier);q('.hmap-lvn').textContent=D.n[night].tc[tier-1]+' か所';q('.hmap-lvd').textContent=D.tiers[tier];}"
    "function pick(k){sel=k;var N=D.n[night],a='',al=q('.hmap-al'),info=q('.hmap-info');"
    "svg.querySelectorAll('.mk').forEach(function(g){g.classList.remove('alt','on');});"
    "if(k<0){al.innerHTML='';info.textContent=D.hint;return;}"
    "var p=N.s[k],h='<b>'+(p.n?p.n+'. ':'')+esc(p.nm)+'</b>'+(p.mu?'('+esc(p.mu)+')':'')+'<br>'+esc(p.i);"
    "if(p.a.length){h+='<div class=\"hmap-alts\"><span>だめだった時の代わり(近い順):</span>';"
    "p.a.forEach(function(t){var q2=N.s[t[0]];"
    "a+='<line x1=\"'+p.x+'\" y1=\"'+p.y+'\" x2=\"'+q2.x+'\" y2=\"'+q2.y+'\" stroke=\"" + ALT_INK + "\" stroke-width=\"1.3\" stroke-dasharray=\"3 3\"/>'"
    "+'<circle cx=\"'+q2.x+'\" cy=\"'+q2.y+'\" r=\"'+(q2.t===1?12.5:8)+'\" fill=\"none\" stroke=\"" + ALT_INK + "\" stroke-width=\"1.3\"/>';"
    "var g=mk(t[0]);if(g)g.classList.add('alt');"
    "h+='<button type=\"button\" class=\"hmap-altb\" data-k=\"'+t[0]+'\">'+(q2.n?q2.n+'. ':'')+esc(q2.nm)+' <small>'+t[1]+' km・晴れ間 '+q2.h+' 時間</small></button>';});"
    "h+='</div>';}else h+='<div class=\"hmap-alts\"><span>'+esc(D.noalt)+'</span></div>';"
    "a+='<circle cx=\"'+p.x+'\" cy=\"'+p.y+'\" r=\"'+(p.t===1?13:9)+'\" fill=\"none\" stroke=\"" + PICKED + "\" stroke-width=\"2.4\"/>';"
    "al.innerHTML=a;var g=mk(k);if(g)g.classList.add('on');info.innerHTML=h;}"
    "function show(){svg.querySelectorAll('g[data-n]').forEach(function(g){g.style.display=(+g.getAttribute('data-n')===night)?'':'none';});"
    "root.querySelectorAll('.hmap-chip').forEach(function(b){b.setAttribute('aria-pressed',(+b.getAttribute('data-night')===night)?'true':'false');});"
    "q('.hmap-cnt').textContent=D.n[night].cnt;var cn=q('.hmap-cn');if(cn)cn.textContent=D.n[night].cnote||'';tiers();pick(-1);}"
    "root.addEventListener('click',function(ev){var c=ev.target.closest('.hmap-chip');if(c){night=+c.getAttribute('data-night');show();return;}"
    "var b=ev.target.closest('[data-k]');if(b){var k=+b.getAttribute('data-k');pick(k===sel&&!b.classList.contains('hmap-altb')?-1:k);}});"
    "q('.hmap-lv').addEventListener('input',function(ev){tier=+ev.target.value;tiers();});"
    "var cc=q('.hmap-cc');if(cc)cc.addEventListener('change',function(ev){svg.classList.toggle('nc',!ev.target.checked);q('.hmap-cl').hidden=!ev.target.checked;});"
    "show();})();"
)


def render(gid, listed, others, cloud=None, origin=None):
    """1 つのコースの地図の HTML の部品(map-panel の中に入れる)。
    gid: ページの中で地図を見分ける名前(例 "casual")。
    listed: 一覧の地点 [{"n"(一覧の番号), "night"(date), "name", "muni", "lat", "lon", "info"(押したときの文), "hours"(晴れ間の時間)}]。
    others: {夜(date): [同じ形の dict(n なし)]}(その夜に条件を通った、一覧に無い主な地点)。
    cloud: night_cloud(...) の返り値(無ければ None)。origin: {"name", "lat", "lon"}。"""
    if not listed:
        return ""
    origin = origin or {"name": ORIGIN_NAME, "lat": 35.681, "lon": 139.767}
    rid = f"hmap-{gid}"
    fr = frame_for(listed, origin)
    ox, oy = fr.xy(origin["lat"], origin["lon"])
    nights = sorted({s["night"] for s in listed})
    start = nights.index(min(listed, key=lambda s: s["n"])["night"])
    per = []
    for d in nights:
        here = sorted((s for s in listed if s["night"] == d), key=lambda s: s["n"])
        names = {s["name"] for s in here}
        per.append(night_sites(here, [o for o in others.get(d, []) if o["name"] not in names], fr, origin))
    bg, land_d = B.background(B.load_land(), fr)

    svg = [f'<svg class="hmap-svg" data-t="{START_TIER}" viewBox="0 0 {B.W} {B.H}" width="100%" role="img" font-family="sans-serif">',
           f"<title>{NAME}</title>", B.defs(f"{rid}-fc").replace('id="bmhx"', f'id="{rid}-hx"'),
           f'<defs><g id="{rid}-st">{B.MARKS["stars"]}</g></defs>', f'<g clip-path="url(#{rid}-fc)">', bg]
    usable = bool(cloud) and cloud.get("status") in ("ok", "partial") and any((cloud.get("nights") or {}).values())
    cnotes = []
    if usable:
        index = {c["id"]: c for c in B.frame_cells(fr)}
        layers = []
        for ni, d in enumerate(nights):
            vals = {k: v for k, v in ((cloud.get("nights") or {}).get(d.isoformat()) or {}).items() if k in index}
            cells = B.cloud_cells(vals, index, fr)
            off = "" if ni == start else ' style="display:none"'
            layers.append(f'<g data-n="{ni}"{off}>{B.cloud_svg(cells).replace("url(#bmhx)", f"url(#{rid}-hx)")}</g>')
            cnotes.append(CLOUD_NIGHT_NONE if not vals else CLOUD_PARTIAL if len(vals) < len(index) else "")
        svg.append(f'<g class="hmap-cw">{"".join(layers)}</g>')
        svg.append(B.coast_again(land_d))
    obox = (ox - 7, oy - 7, ox + 7 + B.text_w(origin["name"], 11) + 3, oy + 7)
    pin_boxes = [(p["x"] - PIN_R, p["y"] - PIN_R, p["x"] + PIN_R, p["y"] + PIN_R) for ss in per for p in ss if p["t"] == 1]
    cities, city_boxes = B.cities_svg(fr, B.load_cities(), pin_boxes + [obox], ox, oy)
    svg.append(B.rings_svg(fr, ox, oy, RINGS_KM, city_boxes + [obox]))
    svg.append(cities)
    svg.append('<g class="hmap-al"></g>')
    for ni, ss in enumerate(per):
        off = "" if ni == start else ' style="display:none"'
        marks = []
        for t in (2, 1):
            for k, p in enumerate(ss):
                if p["t"] != t:
                    continue
                inner = _pin_svg(p["n"]) if t == 1 else '<circle r="11" fill="#fff" fill-opacity="0"/>' + _other_svg(rid)
                marks.append(f'<g class="mk t{t}" data-k="{k}" transform="translate({B.f1(p["x"])},{B.f1(p["y"])})">{inner}</g>')
        svg.append(f'<g data-n="{ni}"{off}>{"".join(marks)}</g>')
    svg.append(B.origin_svg(ox, oy, origin["name"]))
    svg.append("</g>" + B.border() + "</svg>")

    data_n = []
    for ni, (d, ss) in enumerate(zip(nights, per)):
        md, wd = _md(d)
        n1 = sum(1 for p in ss if p["t"] == 1)
        n2 = sum(1 for p in ss if p["t"] == 2)
        cnt = f"{md}({wd})の夜: 一覧の地点 {n1} か所・その夜に条件を通ったほかの主な地点 {n2} か所(地図の枠の中)"
        data_n.append({"s": ss, "cnt": cnt, "tc": [n1, n1 + n2], "cnote": cnotes[ni] if usable else ""})
    data = {"start": start, "tier": START_TIER, "n": data_n, "tiers": list(TIER_TEXT), "hint": HINT,
            "noalt": f"この夜は、{ALT_MIN_KM:.0f} km 以上離れた代わりの候補がありません。"}

    chips = ""
    if len(nights) > 1:
        chips = (f'<div class="hmap-chips" role="group" aria-label="夜" style="--hmap-n:{min(len(nights), 7)}">'
                 + "".join(f'<button type="button" class="hmap-chip" data-night="{i}" aria-pressed="{"true" if i == start else "false"}">'
                           f'{_md(d)[0]}<small>({_md(d)[1]})</small><span>{data_n[i]["tc"][0]}か所</span></button>'
                           for i, d in enumerate(nights))
                 + "</div>")
    lg = lambda inner, box=13: f'<svg width="20" height="20" viewBox="-{box} -{box} {2 * box} {2 * box}" aria-hidden="true">{inner}</svg>'  # noqa: E731
    legend = (f'<span>{lg(_pin_svg(1))} 一覧の地点(番号は一覧と同じ)</span>'
              f'<span>{lg(f"""<g transform="scale(.46)">{B.MARKS["stars"]}</g>""")} ほかの主な地点</span>'
              f'<span>{lg(B.MARKS["origin"], 10)} 出発地</span>')
    if usable:
        cloud_html = ('<label class="hmap-ck"><input type="checkbox" class="hmap-cc" checked> 雲を表示する</label>'
                      f'<div class="hmap-cl"><div class="hmap-lg"><span>{B.swatch(0)} 雲が少ない({B.CLOUD_LOW_PCT} % 未満)</span>'
                      f'<span>{B.swatch(1)} 半分ほど</span><span>{B.swatch(2)} 多い({B.CLOUD_MANY_PCT} % 以上)</span>'
                      f'<span>{B.swatch(None)} 値が無い</span></div>'
                      f'<p class="hmap-sub" style="margin-top:4px">{escape(CLOUD_TEXT)}<span class="hmap-cn">{escape(data_n[start]["cnote"])}</span></p></div>')
        cloud_src = "雲は Open-Meteo(ECMWF IFS 0.25 度)の全部の層の雲量の予報。"
    else:
        why = f"({cloud['stopped']})" if cloud and cloud.get("stopped") else ""
        cloud_html = f'<p class="hmap-sub" style="margin-top:8px">{escape(CLOUD_NONE + why)}</p>'
        cloud_src = ""
    s0 = data_n[start]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    parts = [f"<style>{CSS}</style>", f'<div class="hmap" id="{rid}">',
             f'<h4 class="hmap-h">{NAME}</h4><p class="hmap-tag">{escape(TAGLINE)}</p>', chips,
             f'<p class="hmap-cnt">{escape(s0["cnt"])}</p>', "".join(svg),
             f'<div class="hmap-row"><label for="{rid}-lv" class="hmap-sub" style="margin:0">表示する地点</label>'
             f'<input type="range" id="{rid}-lv" class="hmap-lv" min="1" max="2" step="1" value="{START_TIER}">'
             f'<span class="hmap-lvn">{s0["tc"][START_TIER - 1]} か所</span></div>',
             f'<p class="hmap-sub hmap-lvd">{escape(TIER_TEXT[START_TIER])}</p>',
             f'<div class="hmap-info">{escape(HINT)}</div>',
             f'<div class="hmap-lg">{legend}</div>', cloud_html,
             f'<p class="hmap-sub" style="margin-top:8px">番号のピンは、選んだ夜の一覧の地点です。近すぎるピンは、押しやすいように少し離して置いています。'
             f'「だめだった時の代わり」は、その夜に条件を通った地点のうち、{ALT_MIN_KM:.0f} km 以上離れた近い順の {ALT_COUNT} か所です。'
             f'点線の輪は出発地({escape(origin["name"])})から直線で {"・".join(str(k) for k in RINGS_KM)} km です。'
             "冬の通行止めは見ていません。Google マップへのリンクは、一覧のカードにあります。</p>",
             f'<p class="hmap-sub">出典: 予報はホシビヨリ(Weather data by Open-Meteo.com、CC BY 4.0)。{cloud_src}'
             "海岸線と都市は Natural Earth。位置は緯度経度から置いた目安です。</p>",
             "</div>",
             f'<script type="application/json" class="hmap-data">{payload}</script>',
             f"<script>{JS.replace('%ID%', rid)}</script>"]
    return "".join(x for x in parts if x)
