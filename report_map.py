"""レポートの地図「星空レーダー」(呼び名は利用者の決定 2026-12-08)。generate_report.py --map real を付けたときだけ使う(2026-12-09)。

気軽コース・硬派コースの候補の一覧の横の図(map-panel の中)を、海岸線つきの地図に替える。カード・表・数値は変えない。
- night_cloud_best(...): 地図の全面の夜の雲(全部の層の雲量 cloud_cover。MSM 優先・無い時刻は ECMWF。その夜の暗い時間帯のうち、
  いちばん晴れる続きの 3 時間の平均。利用者の決定 2026-12-09)。GridCloudCache は呼ぶだけ(探索と同じモデル・日数・変数の並びで呼ぶので、探索が取ったマスはそのまま使われる)。
- render(...): 1 つで完結した HTML の部品(図・夜のボタン・つまみ・押したときの文・凡例。外のファイルを読まない)。
描く部分は biyori_map(ビヨリコンシェルの地図の写し。ヤマビヨリの写しと同じ中身)。説明は docs/report-map.md。
標準ライブラリだけ。render は通信しない・同じ入力なら同じ出力。
"""
from __future__ import annotations

import json
import math
import re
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
PIN_R_FAR = 7.5                                        # 先の夜(ECMWF だけで塗る夜)の番号のピンの半径。カードと同じく小さい側(ページの共通の決まり 2。2026-12-20)
PIN_GAP_PX = 19.0                                      # 近すぎるピンを離す間(中心の間)
MARGIN_PX = 10.0                                       # 枠の内側のゆとり(ピンの半径 + 0.5)
START_TIER = 2                                         # つまみの最初の位置(1 = 一覧の地点だけ、2 = ほかの主な地点も)
NIGHT, YELLOW, PICKED = "#2E3A6B", "#F6C945", "#E0562B"   # ピンの塗りは星の色(2026-12-20 本人の決定。もとは #26215C)
# 2026-12-11(作業ブランチ feature/radar-one-map。外せるように別の commit): 黒い地面と白い雲(利用者が 2026-12-10 に見本で決めた見た目)。
# biyori_map/ は変えず、ここで描く(ヤマビヨリの緑の地面と同じやり方)。海・海岸線・輪・都市の点・代わりの線・斜線を黒の上で見える色にした。
DARK_LAND = "#2C2C2A"                                  # 陸地(黒)
DARK_SEA = "#46586B"                                   # 海(白い雲が海の上でも見えるように暗い青灰。仮置き)
DARK_COAST = "#8F8C7E"                                 # 海岸線(biyori_map の COAST と同じ色。黒の上で見える)
CLOUD_WHITE = "#D3D1C7"                                # 雲(白いほど厚い)
CLOUD_WHITE_OPACITY = {1: 0.45, 2: 0.85}               # 半分ほど・多い の不透明度(仮置き)
DARK_RING = 'stroke="#C9D3DE" stroke-opacity="0.85" stroke-width="0.9"'      # 出発地からの輪の線
DARK_CITY = 'r="2.2" fill="#F1EFE8" stroke="#2C2C2A" stroke-width="0.6"/>'   # 都市の点
DARK_HATCH = 'stroke="#FFFFFF" stroke-opacity="0.55"'                          # 値の無いマスの斜線
ALT_INK = "#F1EFE8"                                    # だめだった時の代わりへの点線(黒の上で見える明るい色)
WD = "月火水木金土日"

CLOUD_VARIABLE = "cloud_cover"                         # 全部の層の雲量(星を隠す雲)
CLOUD_PARTIAL = "雲の値を取れなかったマスがあります(斜線)。"
CLOUD_NIGHT_NONE = "この夜は、雲の値がありません(斜線)。"
CLOUD_NONE = "雲の値を取れなかったため、雲は出していません。"
# 2026-12-09(利用者の決定): 雲の塗り方を「MSM 優先・全部の層・夜のうち、いちばん晴れる続きの 3 時間」にする(night_cloud_best)。
# 一覧は地点ごとの「いちばん長い晴れ間(見頃)」で選ぶのに、夜全体の平均・ECMWF だけで塗ると、一覧の地点が全部「多い」になったため
# (調べ C:/temp/cloud-check-20261209/result.md の候補 4)。今までの塗り方(ECMWF だけ・夜全体の平均)は、利用者の決定(2026-12-09 夜)で消した。
BEST_HOURS = 3                                         # いちばん晴れる続きの時間の長さ(仮置き)
CLOUD_PRIORITY = ("MSM", "ECMWF")                      # 時刻ごとの値の優先の順(一覧の計算と同じ。仮置き)
SEA_MARK_PCT = 50.0                                    # 「雲の上」の印: 見頃の区間の雲海指数(観測者より下の雲)の平均がこれ以上(仮置き)
SEA_RING = "#2F86D1"                                   # 「雲の上」の印の輪の色(ピンの絵・色は変えない)
CLOUD_TEXT_BEST = ("雲の色は、その夜の暗い時間帯のうち、いちばん晴れる続きの {h} 時間の雲量の予報です"
                   "(全部の層。0.25 度のマスごと。{src})。夜じゅう晴れるという意味ではありません。雲は予報です(今の観測ではありません)。")
CLOUD_SRC_BEST = "MSM、無い時刻は ECMWF"
CLOUD_SRC_ECMWF_ONLY = "MSM の値を取れなかったため、ECMWF だけ"
CLOUD_SRC_PARTIAL = "MSM、無い時刻は ECMWF。MSM の値を取れなかった所は ECMWF だけ"
# 2026-12-10(利用者の決定): 利用の上限(stop_errors)で止められて、ECMWF が要る点で ECMWF が無いときだけ、説明の文を実際に合う形にする
# (「無い時刻は ECMWF」「ECMWF だけ」と言い切らない)。ほかの場合の文は変えない。
CLOUD_SRC_CUT_MSM = "MSM"                                  # ECMWF を 1 点も取れなかった
CLOUD_SRC_CUT_SOME = "MSM、無い時刻は取れた所だけ ECMWF"   # ECMWF を取れた点もある
CLOUD_CUT = "予報の取得が利用の上限で途中で止まったため、斜線のマスは雲の値を取れていません(雲が無いという意味ではありません)。"
CLOUD_CUT_MSM_ONLY = "MSM の値が無い時刻があり ECMWF を取れなかった所は、MSM のある時刻だけで計算しています。"
# 2026-12-10(利用者の決定): 上限で止められても、その地図に出す夜のどれにも斜線のマスが無いときは、CLOUD_CUT の代わりにこれ
CLOUD_CUT_NO_HATCH = "予報の取得が利用の上限で途中で止まりました。"
SEA_SENTENCE = "雲海の上に出る見込みです(地点より下の雲 {v:.0f} %)。地図の雲の色は地上から見上げた雲なので、この地点には当てはまりません。"
SEA_LEGEND = "雲の上に出る見込みの地点"
SEA_BADGE = "雲海の上の見込み"
TIER_TEXT = ("", "一覧の地点だけ", "その夜に条件を通った、ほかの主な地点も")
HINT = "地点を押すと、予報と、近くの代わりの候補が出ます。"
# 2026-12-12(利用者の決定 2026-12-11 夜: 登山レーダーにそろえる)。予報のある全部の夜を描く・聞かれた夜ごとの上位・0 件の夜も地図を出す。
# 先の夜(MSM の範囲の外。ECMWF で塗る夜)を選んだときの 1 行。前半はヤマビヨリの登山レーダーと同じ言い回し
FAR_NOTE = "先の予報なので、雲の出方は変わりやすいです(粗い予報で塗っています)。"
NIGHT_EMPTY = "この夜は、条件を通った地点がありません。"
OUT_OF_FRAME = "地図の枠に入らない地点 {k} か所は、地図に出していません(一覧のカードにあります)。"
# 2026-12-12 朝(利用者の決定): 先の夜の地点は、その夜の ECMWF の雲が少ない所から選ぶ(地図の塗りと同じ値。cells_cloud)
CLOUD_LEVEL_NAMES = ("少ない", "半分ほど", "多い")      # cloud_level の 0・1・2(地図の凡例と同じ呼び方)
# 2026-12-12 昼(利用者の決定 1): 先の夜は「少ない」の地点だけ(「半分ほど」は入れない)。そのため文は 1 つ
FAR_PICK_TEXT = "先の予報で、粗い予報(ECMWF)の雲が少ない所"


def km(lat1, lon1, lat2, lon2):
    """2 点の間の直線距離(km。generate_report.haversine_km と同じ式)。"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def frame_for(sites, origin):
    """地図の枠: 一覧の地点と出発地が全部入る枠(計算で決める)。sites・origin は lat・lon を持つ dict。"""
    return B.Frame([(s["lat"], s["lon"]) for s in sites] + [(origin["lat"], origin["lon"])], margin=MARGIN_PX)


def fit_sites(sites, origin, land=None):
    """枠が陸地のデータの範囲に収まるように、地図に置く一覧の地点を選ぶ(2026-12-12。夜ごとの上位を置くときだけ使う)。
    全部で収まれば全部。収まらなければ、並びの順(夜の順・番号の順)に 1 つずつ足し、足すと範囲から出る地点は置かない。
    先の夜(ECMWF)の上位は雲で絞らず光害の順なので、八丈島・佐渡・能登などが並び、全部を入れると枠が陸地のデータの範囲から出て、
    地図全体が背景なしの模式図になる(2026-12-12 の調べ)。そのための手当て。→ (置く地点, 置かない地点)"""
    land = B.load_land() if land is None else land
    if B.land_covers(land, frame_for(sites, origin)):
        return list(sites), []
    keep, drop = [], []
    for s in sites:
        if B.land_covers(land, frame_for(keep + [s], origin)):
            keep.append(s)
        else:
            drop.append(s)
    return keep, drop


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


def point_series(hourly, windows, variable=CLOUD_VARIABLE):
    """1 つの格子点の 1 時間ごとの値 → {夜の日付: [暗い時間帯の 1 時間ごとの値(欠けは None)]}。windows: {夜の日付: (始まり, 終わり)}(JST)。
    時刻は始まりの時(分を切り捨て)から終わりまで 1 時間ごと(elevation_cloud.get_level_cloud_forecast と同じ数え方)。"""
    times = (hourly or {}).get("time") or []
    values = (hourly or {}).get(variable) or []
    by_time = {}
    for t, v in zip(times, values):
        try:
            by_time[datetime.fromisoformat(t)] = v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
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
        out[night] = vs
    return out


def merge_first(first, second):
    """時刻ごとに、first(MSM)の値があれば first、無ければ second(ECMWF)。長さは長いほうに合わせる。"""
    first, second = first or [], second or []
    n = max(len(first), len(second))
    pick = lambda xs, k: xs[k] if k < len(xs) else None  # noqa: E731
    return [pick(first, k) if pick(first, k) is not None else pick(second, k) for k in range(n)]


def best_run_mean(values, hours=BEST_HOURS):
    """続きの hours 時間の平均のうち、いちばん小さい値。値の欠けた時刻を含む続きは使わない。
    時間が hours より短い夜は、その全部の平均(欠けがあれば値なし)。使える続きが無ければ None。"""
    if not values:
        return None
    if len(values) < hours:
        return None if any(v is None for v in values) else sum(values) / len(values)
    best = None
    for k in range(len(values) - hours + 1):
        run = values[k:k + hours]
        if any(v is None for v in run):
            continue
        m = sum(run) / hours
        best = m if best is None or m < best else best
    return best


def night_cloud_best(get_ecmwf, get_msm, frames, windows, stop_errors=(), cell=B.CELL_DEG, clock=time.perf_counter,
                     call_count=None, hours=BEST_HOURS):
    """地図の全面の夜の雲(2026-12-09 の塗り方)。get_ecmwf・get_msm(緯度, 経度) は 1 つの格子点の 1 時間ごとの値
    (GridCloudCache.get_hourly を、探索と同じモデル・日数・変数の並びで包んだもの)。
    格子点ごとに、時刻ごとの全部の層の雲量(MSM の値がある時刻は MSM、無い時刻は ECMWF)から、暗い時間帯のうち
    いちばん晴れる続きの hours 時間の平均を出し、マスの値はその四隅の平均(四隅のどれかが無いマスは値なし = 斜線)。
    四隅で選ばれる続きの時間は、点ごとに違うことがある。
    取る順(利用者の決定 2026-12-10): 先に MSM を全部の点で取り、ECMWF は「MSM を取れなかった点」と「塗るのに使う時刻
    (その夜の暗い時間帯)のうち、MSM の値が無い時刻が 1 つでもある点」だけで取る(ecmwf_points。0 点なら ECMWF は 1 回も読まない)。
    値の作り方(時刻ごとに MSM → 無い時刻だけ ECMWF)は変わらないので、MSM がそろった点の値は ECMWF を読まなくても同じ。
    stop_errors を受けたらそこでやめる(MSM の途中なら ECMWF は取らない。取れた分だけを塗る。ECMWF の途中なら、残りの点は
    MSM だけで同じ計算をする)。例外は外へ出さない。
    → {"status", "stopped", "points", "fetched", "seconds", "nights": {夜の日付: {マスの id: 雲量 %}}}(今までの塗り方と同じ形)に、
    塗り方の説明の項目を足したもの。
    fetched は「塗るのに使う時刻の値が、MSM か ECMWF のどちらかでそろった点」の数(2026-12-10 から。ECMWF を取らなかった点を、
    取れなかった点として数えない)。status は fetched が全部なら ok、そろわない点があっても値を取れた点があれば partial、無ければ failed。
    MSM は msm_fetched、ECMWF は ecmwf_points(取りに行く点)・ecmwf_fetched(取れた点)で数える。
    説明の文(2026-12-10 の利用者の決定): stop_errors で止められて、ECMWF が要る点(MSM を取れなかった点・塗るのに使う時刻の
    MSM が欠けた点)で ECMWF が無いときだけ、source_text を CLOUD_SRC_CUT_*、limit_text を CLOUD_CUT(+ MSM のある時刻だけで
    計算した点があれば CLOUD_CUT_MSM_ONLY)にする。ほかの場合は source_text を今までと同じに決め、limit_text は ""。"""
    pts = corner_points(frames, cell)
    t0 = clock()
    calls0 = call_count() if call_count else None
    msm, msm_fetched, stopped = {}, 0, None
    for j, i in pts:
        try:
            hourly = get_msm(round(j * cell, 6), round(i * cell, 6))
        except stop_errors as e:
            stopped = str(e)
            break
        if hourly is None:
            continue
        msm_fetched += 1
        msm[(j, i)] = point_series(hourly, windows)
    t1 = clock()
    calls1 = call_count() if call_count else None
    need = [] if stopped is not None else [p for p in pts if p not in msm or any(None in v for v in msm[p].values())]
    ecm, ecmwf_fetched, ecmwf_stopped = {}, 0, None
    for j, i in need:
        try:
            hourly = get_ecmwf(round(j * cell, 6), round(i * cell, 6))
        except stop_errors as e:
            ecmwf_stopped = str(e)
            break
        if hourly is None:
            continue
        ecmwf_fetched += 1
        ecm[(j, i)] = point_series(hourly, windows)
    t2 = clock()
    calls2 = call_count() if call_count else None
    point_vals = {}
    for p in set(ecm) | set(msm):
        point_vals[p] = {night: best_run_mean(merge_first(msm.get(p, {}).get(night), ecm.get(p, {}).get(night)), hours)
                         for night in windows}
    nights = {}
    for night in windows:
        vals = {}
        for fr in frames:
            for c in B.frame_cells(fr, cell):
                j, i = (int(v) for v in c["id"][1:].split("_"))
                corners = [point_vals.get(p, {}).get(night) for p in ((j, i), (j + 1, i), (j, i + 1), (j + 1, i + 1))]
                if all(v is not None for v in corners):
                    vals[c["id"]] = round(sum(corners) / 4, 1)
        nights[night] = vals
    got = set(ecm) | set(msm)
    fetched = sum(1 for p in pts if p in got and all(
        None not in merge_first(msm.get(p, {}).get(night), ecm.get(p, {}).get(night)) for night in windows))
    status = "ok" if pts and fetched == len(pts) else "partial" if got else "failed"
    lacking = [p for p in pts if p not in ecm and (p not in msm or any(None in v for v in msm[p].values()))]
    cut = (stopped is not None or ecmwf_stopped is not None) and bool(lacking)
    if cut:
        src = CLOUD_SRC_CUT_SOME if ecmwf_fetched else CLOUD_SRC_CUT_MSM
        limit_text = CLOUD_CUT + (CLOUD_CUT_MSM_ONLY if any(p in msm for p in lacking) else "")
    else:
        src = CLOUD_SRC_BEST if pts and msm_fetched == len(pts) else CLOUD_SRC_ECMWF_ONLY if msm_fetched == 0 else CLOUD_SRC_PARTIAL
        limit_text = ""
    return {"status": status, "stopped": stopped, "points": len(pts), "fetched": fetched,
            "seconds": t2 - t0, "nights": nights,
            # 2026-12-09 に足した説明の項目(今ある項目の名前は変えていない)
            "method": f"best{hours}h", "best_hours": hours, "priority": list(CLOUD_PRIORITY), "variable": CLOUD_VARIABLE,
            "source_text": src, "msm_points": len(pts), "msm_fetched": msm_fetched, "msm_stopped": stopped,
            "ecmwf_seconds": t2 - t1, "msm_seconds": t1 - t0,
            "ecmwf_new_calls": None if calls1 is None else calls2 - calls1, "msm_new_calls": None if calls0 is None else calls1 - calls0,
            # 2026-12-10 に足した項目(ECMWF は MSM が欠けた点だけ取る)
            "ecmwf_points": len(need), "ecmwf_fetched": ecmwf_fetched, "ecmwf_stopped": ecmwf_stopped,
            # 2026-12-10 に足した項目(上限で止められたときの説明の文。それ以外は "")
            "limit_text": limit_text}


def summary_line(cloud):
    """generate_report の最後に出す 1 行(night_cloud_best の返り値。2026-12-10 から MSM → MSM が欠けた点だけ ECMWF の順。
    MSM と ECMWF の取得の数・新しい通信・時間を分けて出す)。"""
    e_new, m_new = cloud.get("ecmwf_new_calls"), cloud.get("msm_new_calls")
    text = (f"星空レーダーの雲(全部の層・{B.CELL_DEG} 度・いちばん晴れる続きの {cloud['best_hours']} 時間・MSM 優先): "
            f"格子点 {cloud['points']} 点のうち MSM {cloud['msm_fetched']} 点を取得 / "
            f"ECMWF は MSM が欠けた {cloud['ecmwf_points']} 点だけ(取得 {cloud['ecmwf_fetched']} 点)(状態 {cloud['status']})")
    if e_new is not None and m_new is not None:
        text += f" / 新しく取った格子点 MSM {m_new} 点・ECMWF {e_new} 点(通信 {e_new + m_new} 回)"
    text += f" / MSM {cloud['msm_seconds']:.1f} 秒・ECMWF {cloud['ecmwf_seconds']:.1f} 秒(計 {cloud['seconds']:.1f} 秒)"
    if cloud.get("stopped"):
        text += f" / 途中でやめました(ECMWF は取りに行きません): {cloud['stopped']}"
    if cloud.get("ecmwf_stopped"):
        text += f" / ECMWF は途中でやめました(残りは MSM だけ): {cloud['ecmwf_stopped']}"
    # 2026-12-10(利用者の決定): 上限で止められて説明の文を変えたとき(limit_text があるとき)は、「途中でやめました」が
    # もう出ているので、かっこの中身(「MSM」など)を後ろに付けない
    if cloud.get("source_text") != CLOUD_SRC_BEST and not cloud.get("limit_text"):
        text += f" / {cloud.get('source_text')}"
    return text


# ---- 先の夜の地点を、地図と同じ雲で選ぶ(2026-12-12 朝。利用者の決定) ----

def cell_id(lat, lon, cell=B.CELL_DEG):
    """地点の入る雲のマスの id(biyori_map.base.frame_cells と同じ切り捨て。grid_cell の四捨五入とは違う)。"""
    return f"g{math.floor(lat / cell)}_{math.floor(lon / cell)}"


class _CellBox:
    """1 つのマスだけにかかる枠(night_cloud_best に渡す。frame_cells が使う bounds() だけを持つ)。"""

    def __init__(self, cid, cell=B.CELL_DEG):
        j, i = (int(v) for v in cid[1:].split("_"))
        self.lat, self.lon = (j + 0.5) * cell, (i + 0.5) * cell

    def bounds(self):
        return self.lon, self.lon, self.lat, self.lat


def cells_cloud(get_ecmwf, get_msm, cell_ids, windows, stop_errors=(), call_count=None):
    """マス(cell_id の並び)ごとの夜の雲。地図の塗りと同じ関数(night_cloud_best)を、そのマスだけの枠で呼ぶので、
    同じマス・同じ夜の値は地図と同じになる(四隅の格子点・MSM 優先・いちばん晴れる続きの 3 時間・0.1 に丸め)。
    返り値も night_cloud_best と同じ形(マスが無ければ None。通信しない)。"""
    ids = sorted(set(cell_ids))
    if not ids or not windows:
        return None
    return night_cloud_best(get_ecmwf, get_msm, [_CellBox(c) for c in ids], windows, stop_errors=stop_errors,
                            call_count=call_count)


def cloud_level(value):
    """マスの値 → 0(少ない)・1(半分ほど)・2(多い)・None(値が無い)。境は地図の凡例と同じ(biyori_map.base の
    CLOUD_LOW_PCT・CLOUD_MANY_PCT。base.cloud_cells と同じ比べ方。tests/test_far_night_cloud.py が照合)。"""
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return 0 if value < B.CLOUD_LOW_PCT else 1 if value < B.CLOUD_MANY_PCT else 2


def pick_by_cloud(items, level_of, top):
    """並んだ候補 → (選んだ候補, 選ばなかったが雲の条件を通った候補)。並びの順は変えない。
    雲が「少ない」(0)だけを、並びの順に top 件まで(2026-12-12 昼。利用者の決定 1: 「半分ほど」は足りなくても入れない)。
    「少ない」が 1 つも無ければ 0 件。「半分ほど」(1)・「多い」(2)・値の無い(None)候補は入れない。"""
    few = [c for c in items if level_of(c) == 0]
    return few[:top], few[top:]


def cloud_summary_line(cloud, cells):
    """先の夜の地点を選ぶ雲の 1 行(generate_report の最後に出す)。"""
    e_new, m_new = cloud.get("ecmwf_new_calls"), cloud.get("msm_new_calls")
    text = (f"先の夜の地点を選ぶ雲(地図と同じ値): マス {cells} 個・格子点 {cloud['points']} 点"
            f"(状態 {cloud['status']})")
    if e_new is not None and m_new is not None:
        text += f" / 新しく取った格子点 MSM {m_new} 点・ECMWF {e_new} 点(通信 {e_new + m_new} 回)"
    text += f" / 計 {cloud['seconds']:.1f} 秒"
    if cloud.get("stopped") or cloud.get("ecmwf_stopped"):
        text += f" / 途中でやめました: {cloud.get('stopped') or cloud.get('ecmwf_stopped')}"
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
                    "i": p["info"], "h": "" if p.get("hours") is None else f"{p['hours']:.1f}", "a": [[j, round(d)] for d, j in alts if d >= ALT_MIN_KM][:ALT_COUNT]})
        if sea_mark(p.get("sea")):          # 2026-12-09: 「雲の上」の印(ある地点だけ。無い地点の形は今までと同じ)
            out[-1]["u"] = 1
    return out


def sea_mark(value):
    """見頃の区間の雲海指数(観測者より下の雲 %)→ 「雲の上」の印を付けるか。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= SEA_MARK_PCT


def _sea_ring(r):
    """「雲の上」の印: ピンの外側の輪(白い縁どりつき)。ピンの絵・色は変えない。"""
    return (f'<circle r="{r}" fill="none" stroke="#fff" stroke-width="3.4"/>'
            f'<circle r="{r}" fill="none" stroke="{SEA_RING}" stroke-width="2"/>')


def _pin_svg(n, r=PIN_R):
    k = r / PIN_R                                       # 先の夜の小さいピンは、文字も同じ割合で小さく
    return (f'<circle r="{r}" fill="{NIGHT}" stroke="#fff" stroke-width="1.2"/>'
            f'<text y="{3.7 * k:.1f}" text-anchor="middle" font-size="{10.5 * k:.1f}" font-weight="700" fill="{YELLOW}">{n}</text>')


def _other_svg(rid):
    return f'<use href="#{rid}-st" transform="scale({OTHER_R / 12:.3f})"/>'


# 2026-12-09 昼(仮 3): 地図を大きくする。generate_report が --map real のときだけ図の枠に WIDE_PANEL_CLASS を付ける
# (既定のページの CSS は変えない)。スマホの幅では枠をカードの字下げの外まで広げ、PC の幅では地図の列を広げて、
# 一覧を下へ送っても地図が画面に残るようにする。地図の中の絵の比は変えない(svg は幅に合わせて同じ比で大きくなる)。
WIDE_PANEL_CLASS = "hmap-wide"
WIDE_LAYOUT_CLASS = "hmap-wide-layout"
WIDE_CSS = (
    ".tier2-layout.hmap-wide-layout{grid-template-columns:minmax(0,1fr) minmax(416px,46%)}"
    "@media (min-width:821px) and (min-height:600px){"
    ".map-panel.hmap-wide{position:sticky;top:8px;align-self:start;max-height:calc(100vh - 16px);overflow-y:auto}}"
    "@media (max-width:820px){.tier2-layout.hmap-wide-layout{grid-template-columns:minmax(0,1fr)}"
    ".map-panel.hmap-wide{margin:0 -14px 0 -48px}}"
)
CSS = WIDE_CSS + (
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
) + B.CSS + (
    # 黒い地面の上の文字(利用者の決定 2026-12-11: 黒い地面を入れる)。明るいふちどりは黒の上で強く見えるので、
    # 明るい文字に暗いふちどりにする(biyori_map/ は変えず、あとから書いた決まりで上書きする)
    ".hmap-svg .bm-rl{fill:#E4E2D8;stroke:#2C2C2A;stroke-width:2.4px}"
    ".hmap-svg .bm-lb{fill:#FFFFFF;stroke:#2C2C2A;stroke-width:2.6px}"
)

JS = (
    "(function(){var root=document.getElementById('%ID%');if(!root)return;"
    # データ(.hmap-data)は入れ物(root)のすぐ後ろに置いてある。root の中を探すと見つからず、ここで止まって
    # 夜の切り替え・地点を押す・つまみが動かなかった(2026-12-11 に見つけた不具合)。すぐ後ろの要素を読む
    "var de=root.querySelector('.hmap-data')||root.nextElementSibling;if(!de)return;var D=JSON.parse(de.textContent);"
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
# 2026-12-12: 先の夜(ECMWF で塗る夜)がある地図だけ、夜を替えたときに「先の予報」の 1 行を替え、晴れ間の長さの無い地点
# (先の夜の地点)では代わりの候補のボタンに晴れ間を出さない。先の夜の無い地図のスクリプトは今までと 1 文字も同じ
JS_FAR = (("tiers();pick(-1);}", "var fn=q('.hmap-fn');if(fn){fn.textContent=D.n[night].fnote||'';fn.hidden=!D.n[night].fnote;}tiers();pick(-1);}"),
          ("' km・晴れ間 '+q2.h+' 時間</small>", "' km'+(q2.h?'・晴れ間 '+q2.h+' 時間':'')+'</small>"))


def _js(far):
    js = JS
    if far:
        for a, b in JS_FAR:
            js = js.replace(a, b)
    return js


def _dark_background(fr):
    """海と陸地(陸地は黒)。枠が陸地のデータの範囲から出るとき・データが無いときは、黒い背景だけ(biyori_map.background と同じ分け方)。"""
    land = B.load_land()
    ok = B.land_covers(land, fr)
    rect = (f'<rect x="{B.f1(B.FX0)}" y="{B.f1(B.FY0)}" width="{B.f1(B.FX1 - B.FX0)}" height="{B.f1(B.FY1 - B.FY0)}" '
            f'fill="{DARK_SEA if ok else DARK_LAND}"/>')
    if not ok:
        return rect, ""
    d = B.land_path_d(land, fr)
    return rect + f'<path d="{d}" fill="{DARK_LAND}" stroke="{DARK_COAST}" stroke-width="0.7"/>', d


def _dark_coast(d):
    """海岸線を雲の上にもう一度描く。"""
    return f'<path d="{d}" fill="none" stroke="{DARK_COAST}" stroke-width="0.7"/>' if d else ""


def _white_clouds(svg):
    """biyori_map.cloud_svg の出力の雲の色だけを、白いほど厚い色にする(段階は 2 つのまま)。"""
    for lv in (1, 2):
        svg = svg.replace(f'fill="{B.CLOUD}" fill-opacity="{B.CLOUD_OPACITY[lv]}"',
                          f'fill="{CLOUD_WHITE}" fill-opacity="{CLOUD_WHITE_OPACITY[lv]}"')
    return svg


def _on_dark(svg):
    """黒の上で見えるように、輪の線・都市の点・斜線の色だけを直す(文字は CSS の側で、明るい文字に暗いふちどりにする)。"""
    return (svg.replace(f'stroke="{B.RING}" stroke-width="0.8"', DARK_RING)
               .replace(f'r="2" fill="{B.INK}"/>', DARK_CITY)
               .replace(f'stroke="{B.HATCH}" stroke-opacity="0.45"', DARK_HATCH))


def _dark_swatch(level):
    """凡例の色見本(黒い地面の上に塗る)。level: 0 = 少ない、1 = 半分ほど、2 = 多い、None = 値が無い(斜線)。"""
    inner = f'<rect width="14" height="14" fill="{DARK_LAND}"/>'
    if level is None:
        inner = ('<defs><pattern id="hmaphx3" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<line x1="0" y1="0" x2="0" y2="6" {DARK_HATCH} stroke-width="0.9"/></pattern></defs>'
                 + inner + '<rect width="14" height="14" fill="url(#hmaphx3)"/>')
    elif level:
        inner += f'<rect width="14" height="14" fill="{CLOUD_WHITE}" fill-opacity="{CLOUD_WHITE_OPACITY[level]}"/>'
    return f'<svg width="14" height="14" aria-hidden="true">{inner}<rect width="14" height="14" fill="none" stroke="#5F5E5A" stroke-width="0.5"/></svg>'


def _cloud_text(cloud, hatched=True):
    """雲の説明の文(night_cloud_best の返り値から。上限で止められたときは、その文を後ろに足す)。
    hatched: その地図に出す夜のどれかに斜線(値の無い)のマスがあるか。無いときは「斜線のマスは…」を言わない(2026-12-10)。"""
    limit = cloud.get("limit_text") or ""
    if not hatched and limit.startswith(CLOUD_CUT):
        limit = CLOUD_CUT_NO_HATCH + limit[len(CLOUD_CUT):]
    return (CLOUD_TEXT_BEST.format(h=cloud.get("best_hours", BEST_HOURS), src=cloud.get("source_text") or CLOUD_SRC_BEST)
            + limit)


def render(gid, listed, others, cloud=None, origin=None, *, nights=None, far=(), fit=False, start_night=None):
    """1 つのコースの地図の HTML の部品(map-panel の中に入れる)。
    gid: ページの中で地図を見分ける名前(例 "casual")。
    listed: 一覧の地点 [{"n"(一覧の番号), "night"(date), "name", "muni", "lat", "lon", "info"(押したときの文), "hours"(晴れ間の時間)}]。
    others: {夜(date): [同じ形の dict(n なし)]}(その夜に条件を通った、一覧に無い主な地点)。
    cloud: night_cloud_best(...) の返り値(無ければ None)。origin: {"name", "lat", "lon"}。
    2026-12-12 に足した引数(どれも省けば今までと 1 文字も同じ):
    nights: 地図で選べる夜(date の並び)。一覧の地点が無い夜も、雲だけの地図と「この夜は、条件を通った地点がありません。」で出す。
    far: 先の夜(ECMWF で塗る夜)の set。選んだときに FAR_NOTE の 1 行を出す。
    fit: 枠が陸地のデータの範囲に収まるように一覧の地点を選ぶ(fit_sites)。置かない地点は、その夜の 1 行で数を言う。
    start_night: 最初に開く夜(無ければ今までどおり、いちばん小さい番号の地点の夜)。"""
    if not listed and not nights:
        return ""
    origin = origin or {"name": ORIGIN_NAME, "lat": 35.681, "lon": 139.767}
    rid = f"hmap-{gid}"
    dropped = []
    if fit:
        listed, dropped = fit_sites(listed, origin)
    fr = frame_for(listed, origin)
    ox, oy = fr.xy(origin["lat"], origin["lon"])
    far = set(far or ())
    nights = sorted({s["night"] for s in listed} | set(nights or ()) | {s["night"] for s in dropped})
    if start_night in nights:
        start = nights.index(start_night)
    else:
        start = nights.index(min(listed, key=lambda s: s["n"])["night"]) if listed else 0
    per = []
    for d in nights:
        here = sorted((s for s in listed if s["night"] == d), key=lambda s: s["n"])
        names = {s["name"] for s in here}
        per.append(night_sites(here, [o for o in others.get(d, []) if o["name"] not in names], fr, origin))
    bg, land_d = _dark_background(fr)

    svg = [f'<svg class="hmap-svg" data-t="{START_TIER}" viewBox="0 0 {B.W} {B.H}" width="100%" role="img" font-family="sans-serif">',
           f"<title>{NAME}</title>", _on_dark(B.defs(f"{rid}-fc")).replace('id="bmhx"', f'id="{rid}-hx"'),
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
            layers.append(f'<g data-n="{ni}"{off}>{_white_clouds(B.cloud_svg(cells)).replace("url(#bmhx)", f"url(#{rid}-hx)")}</g>')
            cnotes.append(CLOUD_NIGHT_NONE if not vals else CLOUD_PARTIAL if len(vals) < len(index) else "")
        svg.append(f'<g class="hmap-cw">{"".join(layers)}</g>')
        svg.append(_dark_coast(land_d))
    obox = (ox - 7, oy - 7, ox + 7 + B.text_w(origin["name"], 11) + 3, oy + 7)
    pin_boxes = [(p["x"] - PIN_R, p["y"] - PIN_R, p["x"] + PIN_R, p["y"] + PIN_R) for ss in per for p in ss if p["t"] == 1]
    cities, city_boxes = B.cities_svg(fr, B.load_cities(), pin_boxes + [obox], ox, oy)
    svg.append(_on_dark(B.rings_svg(fr, ox, oy, RINGS_KM, city_boxes + [obox])))
    svg.append(_on_dark(cities))
    svg.append('<g class="hmap-al"></g>')
    for ni, ss in enumerate(per):
        off = "" if ni == start else ' style="display:none"'
        pr = PIN_R_FAR if nights[ni] in far else PIN_R
        marks = []
        for t in (2, 1):
            for k, p in enumerate(ss):
                if p["t"] != t:
                    continue
                inner = _pin_svg(p["n"], pr) if t == 1 else '<circle r="11" fill="#fff" fill-opacity="0"/>' + _other_svg(rid)
                if p.get("u"):
                    inner = _sea_ring(pr + 3 if t == 1 else OTHER_R + 3) + inner
                marks.append(f'<g class="mk t{t}" data-k="{k}" transform="translate({B.f1(p["x"])},{B.f1(p["y"])})">{inner}</g>')
        svg.append(f'<g data-n="{ni}"{off}>{"".join(marks)}</g>')
    svg.append(B.origin_svg(ox, oy, origin["name"]))
    svg.append("</g>" + B.border() + "</svg>")

    data_n = []
    for ni, (d, ss) in enumerate(zip(nights, per)):
        md, wd = _md(d)
        n1 = sum(1 for p in ss if p["t"] == 1)
        n2 = sum(1 for p in ss if p["t"] == 2)
        k_out = sum(1 for s in dropped if s["night"] == d)
        cnt = f"{md}({wd})の夜: 一覧の地点 {n1} か所・その夜に条件を通ったほかの主な地点 {n2} か所(地図の枠の中)"
        if n1 == 0 and n2 == 0 and k_out == 0:
            cnt = f"{md}({wd})の夜: {NIGHT_EMPTY}"          # 2026-12-12: 0 件の夜も地図(雲だけ)を出す
        if k_out:
            cnt += "。" + OUT_OF_FRAME.format(k=k_out)
        data_n.append({"s": ss, "cnt": cnt, "tc": [n1, n1 + n2], "cnote": cnotes[ni] if usable else ""})
        if far:
            data_n[-1]["fnote"] = FAR_NOTE if d in far else ""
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
    if any(p.get("u") for ss in per for p in ss):          # 2026-12-09: 印のある地点があるときだけ
        legend += f'<span>{lg(_sea_ring(PIN_R + 3) + _pin_svg(1), 15)} {SEA_LEGEND}</span>'
    if usable:
        cloud_html = ('<label class="hmap-ck"><input type="checkbox" class="hmap-cc" checked> 雲を表示する</label>'
                      f'<div class="hmap-cl"><div class="hmap-lg"><span>{_dark_swatch(0)} 雲が少ない({B.CLOUD_LOW_PCT} % 未満)</span>'
                      f'<span>{_dark_swatch(1)} 半分ほど(白いほど厚い)</span><span>{_dark_swatch(2)} 多い({B.CLOUD_MANY_PCT} % 以上)</span>'
                      f'<span>{_dark_swatch(None)} 値が無い</span></div>'
                      f'<p class="hmap-sub" style="margin-top:4px">{escape(_cloud_text(cloud, any(cnotes)))}<span class="hmap-cn">{escape(data_n[start]["cnote"])}</span></p></div>')
        cloud_src = "雲は Open-Meteo(気象庁 MSM と ECMWF IFS 0.25 度)の全部の層の雲量の予報。"
    else:
        why = f"({cloud['stopped']})" if cloud and cloud.get("stopped") else ""
        cloud_html = f'<p class="hmap-sub" style="margin-top:8px">{escape(CLOUD_NONE + why)}</p>'
        cloud_src = ""
    s0 = data_n[start]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    parts = [f"<style>{CSS}</style>", f'<div class="hmap" id="{rid}">',
             f'<h4 class="hmap-h">{NAME}</h4><p class="hmap-tag">{escape(TAGLINE)}</p>', chips,
             f'<p class="hmap-cnt">{escape(s0["cnt"])}</p>',
             (f'<p class="hmap-sub hmap-fn"{"" if s0["fnote"] else " hidden"}>{escape(s0["fnote"])}</p>' if far else ""),
             "".join(svg),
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
             f"<script>{_js(far).replace('%ID%', rid)}</script>"]
    return "".join(x for x in parts if x)


# ---- 週末ページへの写し(2026-12-11。利用者の決定 2026-12-10「週末ページに、レポートの星空レーダーを載せる」) ----
# --map real のレポートだけ、地図のかたまり(render の出力)の前後に HTML のコメントの目印を付ける(見た目は変わらない)。
# scripts/weekend_page.py が目印で地図をそのまま取り出す(数値・マス・文を作り直さない)。nights は地図の夜(render の夜の並びと同じ順)。
RADAR_BEGIN = "<!-- hoshibiyori-radar:begin course={gid} nights={nights} -->"
RADAR_END = "<!-- hoshibiyori-radar:end course={gid} -->"
_RADAR_RE = re.compile(r"<!-- hoshibiyori-radar:begin course=([a-z]+) nights=([0-9,-]*) -->(.*?)<!-- hoshibiyori-radar:end course=\1 -->", re.S)
_DATA_RE = re.compile(r'(<script type="application/json" class="hmap-data">)(.*?)(</script>)', re.S)


def marked(gid, part, listed, nights=()):
    """render の出力に、目印を前後に付ける(part が空なら空のまま)。listed: render に渡した一覧の地点。
    nights: render に渡した夜(2026-12-12。一覧の地点が無い夜も地図の夜に入れる。省けば今までと同じ)。"""
    if not part:
        return part
    nights = ",".join(d.isoformat() for d in sorted({s["night"] for s in listed} | set(nights or ())))
    return RADAR_BEGIN.format(gid=gid, nights=nights) + part + RADAR_END.format(gid=gid)


def find_radars(text):
    """レポートの HTML → [{"course", "nights": [date], "html": 地図のかたまり}](目印の順)。目印が無ければ []。"""
    from datetime import date
    out = []
    for m in _RADAR_RE.finditer(text):
        nights = [date.fromisoformat(x) for x in m.group(2).split(",") if x]
        out.append({"course": m.group(1), "nights": nights, "html": m.group(3)})
    return out


def with_start(part, start):
    """地図のかたまりの、最初に開く夜(データの start)だけを差し替える。ほかは 1 文字も変えない。
    夜の層・ボタンの表示は、読み込んだときにスクリプトが start に合わせる。"""
    m = _DATA_RE.search(part)
    if not m:
        return part
    data = json.loads(m.group(2).replace("<\\/", "</"))
    if data.get("start") == start:
        return part
    data["start"] = start
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return part[:m.start(2)] + payload + part[m.end(2):]


# ---- 週末ページの夜だけの地図(2026-12-12。利用者の言葉「19〜20の場合はその日にち分だけ表示してほしい」) ----
# render の出力(地図のかたまり)から、指定した夜だけを残す。雲・地点・番号・文は作り直さない(残す夜の分は 1 文字も変えない)。
# 最初に開く夜の見た目(ボタンの押された状態・見える層・件数の 1 行など)も、スクリプトを待たずに start の夜に合わせる。
_LAYER_RE = re.compile(r'<g data-n="(\d+)"(?: style="display:none")?>')
_CHIPS_RE = re.compile(r'(<div class="hmap-chips" role="group" aria-label="夜" style="--hmap-n:)\d+(">)(.*?)(</div>)', re.S)
_CHIP_RE = re.compile(r'<button type="button" class="hmap-chip" data-night="(\d+)" aria-pressed="(?:true|false)">(.*?)</button>', re.S)


def _g_end(text, i):
    """text[i] から始まる <g ...> の、対になる </g> の終わりの位置(入れ子の <g> を数える)。"""
    depth = 0
    pos = i
    tag = re.compile(r"<g[\s>]|</g>")
    while True:
        m = tag.search(text, pos)
        if m is None:
            raise ValueError("星空レーダー: <g> の閉じタグが無い")
        depth += -1 if m.group(0) == "</g>" else 1
        pos = m.end()
        if depth == 0:
            return pos


def night_count(part, i):
    """地図のかたまりの i 番目の夜の「一覧の地点」の数(夜のボタンに出す数。データの tc[0])。読めなければ None。"""
    m = _DATA_RE.search(part)
    if not m:
        return None
    n = json.loads(m.group(2).replace("<\\/", "</")).get("n") or []
    return n[i]["tc"][0] if 0 <= i < len(n) else None


def only_nights(part, keep, start=0):
    """地図のかたまりから、keep(地図の夜の添字の並び。小さい順)の夜だけを残し、start(残した夜の中の添字)の夜で開く。
    ほかの夜の雲の層・ピンの層・ボタン・データは HTML から除く。残した夜のボタン・層・データは、番号だけ 0 からに振り直す。
    夜が 1 つだけになっても、ボタン(日付と地点の数)は残す。"""
    m = _DATA_RE.search(part)
    if not m:
        return part
    data = json.loads(m.group(2).replace("<\\/", "</"))
    old_n = data.get("n") or []
    keep = sorted(set(k for k in keep if 0 <= k < len(old_n)))
    if not keep:
        return part
    start = min(max(start, 0), len(keep) - 1)
    if keep == list(range(len(old_n))) and data.get("start") == keep[start]:
        return part                                     # 何も変わらない(作ったときの見た目のまま)
    new_of = {old: new for new, old in enumerate(keep)}
    data["n"] = [old_n[k] for k in keep]
    data["start"] = start
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    out = part[:m.start(2)] + payload + part[m.end(2):]

    # 夜の層(雲の層とピンの層。どちらも <g data-n="i">)。後ろから差し替える(位置がずれないように)
    spans = []
    for lm in _LAYER_RE.finditer(out):
        spans.append((lm.start(), _g_end(out, lm.start()), int(lm.group(1)), lm.end()))
    for a, b, old, head_end in reversed(spans):
        if old not in new_of:
            out = out[:a] + out[b:]
            continue
        ni = new_of[old]
        head = f'<g data-n="{ni}"' + ("" if ni == start else ' style="display:none"') + ">"
        out = out[:a] + head + out[head_end:]

    # 夜のボタン
    cm = _CHIPS_RE.search(out)
    if cm:
        chips = []
        for bm in _CHIP_RE.finditer(cm.group(3)):
            old = int(bm.group(1))
            if old in new_of:
                ni = new_of[old]
                chips.append(f'<button type="button" class="hmap-chip" data-night="{ni}" '
                             f'aria-pressed="{"true" if ni == start else "false"}">{bm.group(2)}</button>')
        out = (out[:cm.start()] + cm.group(1) + str(min(len(keep), 7)) + cm.group(2) + "".join(chips) + cm.group(4)
               + out[cm.end():])

    # 最初に開く夜の文(件数・先の予報の 1 行・表示する地点の数・雲の 1 行)
    s0 = data["n"][start]
    out = re.sub(r'<p class="hmap-cnt">.*?</p>', lambda _: f'<p class="hmap-cnt">{escape(s0["cnt"])}</p>', out, count=1, flags=re.S)
    if "fnote" in s0:
        out = re.sub(r'<p class="hmap-sub hmap-fn"(?: hidden)?>.*?</p>',
                     lambda _: f'<p class="hmap-sub hmap-fn"{"" if s0["fnote"] else " hidden"}>{escape(s0["fnote"])}</p>',
                     out, count=1, flags=re.S)
    tier = data.get("tier", START_TIER)
    out = re.sub(r'<span class="hmap-lvn">.*?</span>', lambda _: f'<span class="hmap-lvn">{s0["tc"][tier - 1]} か所</span>',
                 out, count=1, flags=re.S)
    out = re.sub(r'<span class="hmap-cn">.*?</span>', lambda _: f'<span class="hmap-cn">{escape(s0.get("cnote") or "")}</span>',
                 out, count=1, flags=re.S)
    return out
