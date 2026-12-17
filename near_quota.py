"""1 つの夜の一覧の「近場の枠」(利用者の決定 2026-12-17。案 1)。通信・計算のやり直しはしない。

- 上位 LIST_SIZE 件のうち NEAR_SLOTS 件までを、東京駅から直線 NEAR_KM 以内の地点にする。点数・暗さ・雲・月の条件と night_rank は変えず、
  どの地点を一覧に入れるかだけを変える。並びは night_rank の順のまま。
- 近場が枠より少ない夜は、あるぶんだけ入れ、空いた分はほかの地点で埋める。
- 離島(船・飛行機が要る)は、近くても近場の枠に数えない(generate_report.is_island と同じ表)。
"""
from __future__ import annotations

LIST_SIZE = 10         # 一覧の件数(地図の番号と同じ。scripts/asked_night_map.TOP_N)
NEAR_SLOTS = 5         # 近場の枠
NEAR_KM = 150.0        # 近場の距離(東京駅からの直線)


def pick(items: list, is_near, size: int = LIST_SIZE, slots: int = NEAR_SLOTS) -> tuple[list, list]:
    """順位の順に並んだ items → (一覧に入れるもの(順位の順), そのうち枠が無ければ入らなかったもの)。"""
    near = [i for i, x in enumerate(items) if is_near(x)][:slots]
    rest = [i for i in range(len(items)) if i not in near][:max(size - len(near), 0)]
    chosen = sorted(near + rest)
    return [items[i] for i in chosen], [items[i] for i in chosen if i >= size]


def is_near(lat, lon, name: str, municipality: str) -> bool:
    """近場の枠に数える地点か。"""
    import generate_report as gr     # 距離と離島の表の正本(読み込みが循環しないよう、ここで読む)
    return gr.distance_from_tokyo_km(lat, lon) <= NEAR_KM and not gr.is_island(name, municipality)


def mark(records: list[dict], sites: list[dict]) -> None:
    """聞かれた夜の地点の記録に list_rank(一覧の順。主な地点の 1〜LIST_SIZE。ほかは None)と near_quota(枠で入ったか)を付ける。"""
    for r in records:
        r["list_rank"], r["near_quota"] = None, False
    pairs = sorted([(r, s) for r, s in zip(records, sites) if r["status"] == "passed" and r["is_primary"]], key=lambda p: p[0]["night_rank"])
    chosen, added = pick(pairs, lambda p: is_near(p[1]["lat"], p[1]["lon"], p[1]["name"], p[1]["municipality"]))
    for i, (r, _) in enumerate(chosen, 1):
        r["list_rank"] = i
    for r, _ in added:
        r["near_quota"] = True
