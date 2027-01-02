"""「今週末の星空撮影」ページ(HTML)を report.html から生成する(通信しない)。

数値・表・カードはコードが report.html から作る(読み写さない)。結論・天気の概況などの文章は、
エージェントが書く解説JSON(hoshibiyori-weekend-commentary/2: verdict と extra_notes)から差し込む。数値→解説→描画の三層で、
星空ガイド(AGENTS.md 第10節)と同じ考え方。解説の数値は、このスクリプトや report_courses.py の出力から取ること。

使い方:
    py -X utf8 scripts/weekend_page.py
    py -X utf8 scripts/weekend_page.py --commentary out/weekend_commentary.json --top 6
    py -X utf8 scripts/weekend_page.py --dates 2026-10-17 2026-10-18 --out out/foo.html

終了コード: 0=出力した / 2=report.html が無い・生成日時が今日(JST)でない(--allow-stale で出力) /
            3=想定の構造でないため解析できなかった / 4=出力先が既にある(--force で上書き) /
            5=解説JSON(または access_check_notes.json)が不正、または verdict が候補データと食い違う。

天気の概況は weekend-commentary には書かない。generate_report.py の天気図解説(weather_map_commentary.json、schema /2)を
唯一の情報源にし、検証は generate_report._valid_commentary を再利用する(無効・期限切れ・レポートの天気図と食い違うときは
本文を出さず「未更新」の一行にする。終了コードは0)。

星空・星座モードのレポート(report_stars.html)も読める(2026-11-16。`--report report_stars.html` か `--target stars`)。
このモードのカードにはスコアと「狙い目」が無いため、カード・一覧表にスコアを出さず、見頃には「晴れ間 N時間」を出す
(report_courses.py の解析結果の score・best_time が null)。天の川モードの出力は変えていない。

既存のファイルは上書きしない(別セッションが同名のファイルを上書きして、先に作った版が消えた実例がある)。
HTMLの構造は generate_report.py に合わせてあり、report_courses.py の解析関数を使う。標準ライブラリのみ
(離島の判定に generate_report.CASUAL_EXCLUDED_MUNICIPALITIES を読むだけで、generate_report には手を入れない)。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_courses as rc  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import report_map  # noqa: E402  星空レーダーの取り出し(2026-12-11)
from hb_paths import resolve_data_root  # noqa: E402

ROOT = rc.ROOT
JST = rc.JST
EXIT_OK, EXIT_STALE, EXIT_PARSE, EXIT_EXISTS, EXIT_COMMENTARY = 0, 2, 3, 4, 5
COMMENTARY_SCHEMA = "hoshibiyori-weekend-commentary/2"
COMMENTARY_LEGACY_SCHEMAS = ("hoshibiyori-weekend-commentary/1",)  # /1 は読めるが weather 欄は無視する
ACCESS_NOTES_SCHEMA = "hoshibiyori-access-notes/1"
TONES = ("good", "neutral", "warn", "fc")   # fc = 予報の確かさ(「先の予報なので変わりやすい」など。黄色系。2026-12-20 本人の決定)
MAX_VERDICTS = 4
FAR_KM = 250  # generate_report.CASUAL_RADIUS_KM と同じ(気軽コースの距離条件)
WEEKDAYS = "月火水木金土日"
WEATHER_ROOT = resolve_data_root(ROOT)  # 天気図の画像パス(weather_map_commentary.json の images)の基準。テストで差し替える
# generate_report.render_weather_map_section と同じ文言
WEATHER_SOURCE = "出典: 気象庁ホームページ(https://www.jma.go.jp/bosai/weather_map/)。"


class CommentaryError(Exception):
    """解説JSON・アクセス注記が不正。メッセージに不正な場所を入れる。"""


# --- 日付 -------------------------------------------------------------------------------

def default_dates(generated: date) -> list[date]:
    """レポート生成日(JST)以降の最初の土曜と日曜。生成日が土・日ならその日を含む。

    日曜に生成した場合は、その日曜だけ(来週の土曜は「今週末」ではないため)。
    """
    wd = generated.weekday()  # 土=5, 日=6
    if wd == 6:
        return [generated]
    sat = generated + timedelta(days=(5 - wd) % 7)
    return [sat, sat + timedelta(days=1)]


def day_label(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAYS[d.weekday()]})"


def night_name(d: date) -> str:
    return f"{WEEKDAYS[d.weekday()]}曜の夜"


def weekend_word(generated: date, nights: list[date]) -> str:
    """題の頭の言葉(2026-12-12)。ページの夜が全部土・日なら、生成日から最初の夜まで 7 日未満は「今週末」、
    7〜13 日は「来週末」。それより先(14 日以上)か、週末でない夜を含むときは "" (日付だけの題にする)。"""
    if not nights or any(d.weekday() < 5 for d in nights):
        return ""
    days = (nights[0] - generated).days
    return "今週末" if days < 7 else "来週末" if days < 14 else ""


def page_heading(generated: date, nights: list[date]) -> str:
    """「今週末の星空撮影」「来週末の星空撮影」「星空撮影」のどれか(<title> と <h1> に使う)。"""
    w = weekend_word(generated, nights)
    return f"{w}の星空撮影" if w else "星空撮影"


# --- report.html の解析(report_courses.py の解析を使う) ------------------------------------------

def parse_moon_timeline(root: rc.Node, generated: date) -> dict[date, dict]:
    """月齢タイムライン(div.moon-tick)を {夜の日付: {icon, detail}} にする。年はレポート生成日から補う。"""
    ticks = rc._find_all(root, "div", "moon-tick")
    if not ticks:
        raise rc.ParseError("月齢タイムライン: div.moon-tick が1つも無い")
    out: dict[date, dict] = {}
    for t in ticks:
        where = "月齢タイムライン"
        md = rc._match(r"(\d{2})/(\d{2})", rc._norm(rc._one(t, "div", "moon-date", where).text()), f"{where} 日付")
        year = generated.year
        d = date(year, int(md.group(1)), int(md.group(2)))
        if (generated - d).days > 180:  # 年またぎ(12月生成で1月の夜)
            d = date(year + 1, d.month, d.day)
        out[d] = {"icon": rc._norm(rc._one(t, "div", "moon-icon", where).text()),
                  "detail": rc._norm(rc._one(t, "div", "moon-detail", where).text())}
    return out


def parse_footer(text: str) -> list[str]:
    """report.html のフッター(出典・免責)の各段落の内側のHTMLを返す(自分たちの generate_report.py が作った固定文)。"""
    m = re.search(r'<footer class="page-footer">(.*?)</footer>', text, re.S)
    if not m:
        raise rc.ParseError("フッター: <footer class=\"page-footer\"> が無い")
    paras = re.findall(r'<p class="attribution">(.*?)</p>', m.group(1), re.S)
    if not paras:
        raise rc.ParseError("フッター: 出典・免責の段落(p.attribution)が無い")
    return [re.sub(r"\s+", " ", p).strip() for p in paras]


def parse_weather_map(root: rc.Node) -> dict | None:
    """report.html の「地上天気図(気象庁)」ブロックから、画像のsrc(実況・+24h・+48hの順)と取得時刻を返す。
    ブロックが無ければ None(Playwright が無く天気図を省略したレポート)。あるのに形が違えば ParseError。"""
    blocks = [b for b in rc._find_all(root, "div", "wmap-block")
              if any(h.text().strip().startswith("地上天気図") for h in rc._find_all(b, "h3"))]
    if not blocks:
        return None
    if len(blocks) != 1:
        raise rc.ParseError(f"天気図: 地上天気図のブロックが{len(blocks)}個(1個を想定)")
    b = blocks[0]
    srcs = [i.attrs.get("data-src") or i.attrs.get("src") for i in rc._find_all(b, "img")]   # 埋め込んだ画像は元の相対パスを data-src に持つ(2026-12-20)
    if len(srcs) != 3 or not all(srcs):
        raise rc.ParseError(f"天気図: 画像が{len(srcs)}枚(3枚を想定)")
    fetched = None
    for p in rc._find_all(b, "p", "wmap-caveat"):
        m = re.fullmatch(r"天気図の取得時刻:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", rc._norm(p.text()))
        if m:
            fetched = m.group(1)
    return {"srcs": srcs, "fetched": fetched}


def load_report(text: str) -> dict:
    root = rc.parse_html(text)
    generated = rc.parse_generated_at(root)
    target = rc.parse_target_mode(root)
    courses = rc.parse_courses(root, target == "stars")
    return {"generated": generated, "target": target, "courses": courses, "wmap": parse_weather_map(root),
            "moon": parse_moon_timeline(root, generated.date()), "footer": parse_footer(text),
            "radars": report_map.find_radars(text), "night_tops": parse_night_tops(text)}


_NIGHT_TOPS_RE = re.compile(r'<script type="application/json" class="hb-night-tops">(.*?)</script>', re.S)


def parse_night_tops(text: str) -> dict | None:
    """夜ごとの上位(2026-12-12。--map real のレポートだけにある。generate_report.build_real_maps_by_night)→
    {夜の日付 iso: {"kind": "msm" | "ecmwf", "casual": [カード], "hardcore": [カード]}}。無ければ None(今までのレポート)。"""
    m = _NIGHT_TOPS_RE.search(text)
    if not m:
        return None
    try:
        data = json.loads(m.group(1).replace("<\\/", "</"))
    except ValueError as e:
        raise rc.ParseError(f"夜ごとの上位(hb-night-tops)の JSON が読めない: {e}") from e
    if not isinstance(data, dict) or data.get("schema") != "hoshibiyori-night-tops/1" or not isinstance(data.get("nights"), dict):
        raise rc.ParseError("夜ごとの上位(hb-night-tops)の形が想定と違う")
    return data["nights"]


# --- 解説JSON・アクセス注記 ---------------------------------------------------------------------

def _need(cond: bool, msg: str) -> None:
    if not cond:
        raise CommentaryError(msg)


def _is_str(v) -> bool:
    return isinstance(v, str) and v.strip() != ""


def validate_commentary(data) -> dict:
    """verdict と extra_notes を検査する。weather 欄は廃止(天気図の解説は weather_map_commentary.json が唯一の情報源)で、
    あっても無視して warnings に入れる(エラーにしない)。"""
    _need(isinstance(data, dict), "解説JSONのトップが{...}(オブジェクト)でない")
    schema = data.get("schema")
    _need(schema == COMMENTARY_SCHEMA or schema in COMMENTARY_LEGACY_SCHEMAS,
          f"schema が {COMMENTARY_SCHEMA!r} でない({schema!r})")
    _need("verdict" in data, "verdict(結論ボックスの配列)が無い")
    verdict = data["verdict"]
    _need(isinstance(verdict, list), "verdict が配列でない")
    _need(len(verdict) <= MAX_VERDICTS, f"verdict が{len(verdict)}件(最大{MAX_VERDICTS}件)")
    for i, v in enumerate(verdict):
        w = f"verdict[{i}]"
        _need(isinstance(v, dict), f"{w} がオブジェクトでない")
        _need(_is_str(v.get("title")), f"{w}.title が文字列でない・空")
        _need(_is_str(v.get("body")), f"{w}.body が文字列でない・空")
        _need(v.get("tone") in TONES, f"{w}.tone が {'/'.join(TONES)} のいずれかでない({v.get('tone')!r})")
    extra = data.get("extra_notes", [])
    _need(isinstance(extra, list) and all(_is_str(x) for x in extra), "extra_notes が文字列の配列でない")
    warnings = []
    if "weather" in data:
        warnings.append("解説JSONの weather 欄は廃止されたため無視しました(天気の概況は weather_map_commentary.json "
                        "[schema /2]から出します。AGENTS.md 第12節)。")
    if schema in COMMENTARY_LEGACY_SCHEMAS:
        warnings.append(f"解説JSONの schema {schema} は旧形式です。{COMMENTARY_SCHEMA} に改めてください(verdict と extra_notes のみ)。")
    return {"verdict": verdict, "extra_notes": extra, "warnings": warnings}


# --- verdict の機械検査(施設名・時刻・件数・時間・%・距離・光害(ALR)が候補データと一致するか) ------------------

_COUNT_RE = re.compile(r"(\d+)\s*(?:件|地点|か所|ヶ所|箇所)")
_HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*時間")
_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)(?:\s*[〜~～]\s*(\d+(?:\.\d+)?))?\s*%")
_KM_RE = re.compile(r"(\d+)\s*km")
_MAG_RE = re.compile(r"(\d+\.\d+)\s*mag")
_ALR_RE = re.compile(r"ALR\s*(\d+(?:\.\d+)?)")
_TIME_RE = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)")
MIN_ALIAS_LEN = 3


def load_spot_names(path: Path | None) -> list[str]:
    """地点マスター(stargazing_spots.json)の spots の name。無い・読めないときは空(report の地点名だけで照合する)。"""
    if path is None or not path.is_file():
        return []
    try:
        spots = json.loads(path.read_text(encoding="utf-8")).get("spots", [])
        return [s["name"] for s in spots if isinstance(s, dict) and isinstance(s.get("name"), str)]
    except (OSError, ValueError, AttributeError):
        return []


def _aliases(name: str) -> set[str]:
    """地点名と、「・」「（）」で区切った各部分(「能登半島・白米千枚田」→「白米千枚田」など)。部分は短すぎるものを除く。"""
    parts = {p.strip() for p in re.split(r"[・（）()]", name)}
    return {name} | {p for p in parts if len(p) >= MIN_ALIAS_LEN}  # 地点名そのものは短くても(例: 白州)必ず入れる


def _hm(s: str) -> str:
    h, m = s.split(":")
    return f"{int(h):02d}:{m}"


def _window_hours(window: str) -> float | None:
    m = re.match(r"(\d{2}):(\d{2})〜(\d{2}):(\d{2})", window)
    if not m:
        return None
    a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
    return round(((b - a) % (24 * 60)) / 60, 1)


def check_verdict(commentary: dict, report: dict, vocabulary: list[str]) -> None:
    """verdict の title/body を候補データと照合する。食い違いがあれば、全件をまとめて CommentaryError にする。

    - 地点名(地点マスターの name と、その「・」区切りの部分): レポートの候補にある地点だけ書ける。
    - HH:MM: いずれかの候補の見頃の始端・終端・狙い目に一致する。文中の地点が1つに決まれば、その地点の時刻に限る。
      (星空・星座モードには狙い目が無いので、見頃の始端・終端だけ)
    - N件/N地点: コースの件数・夜ごとの件数・全体の件数のどれか。
    - N時間: 月齢タイムラインの無月時間か、見頃の長さ(星空・星座モードではカードの晴れ間の時間も)。
      N%: 候補の雲量かレポートの気象メモ中の%。
    - Nkm: 候補の東京からの距離。ALR N.NN: 候補の光害(相対指数)。N.NN mag(空の明るさの等級)はレポートに無いので書けない。
    検査しないもの: 日付、地点名を含まない文での「どの地点の」時刻かの対応、extra_notes。
    """
    cands = [c for course in report["courses"] for c in course["candidates"]]
    # 2026-12-12: 夜ごとの上位があるレポートは、ページに出るその夜のカードの地点・数値も書ける
    tops_cards = [c for e in (report.get("night_tops") or {}).values() for k in ("casual", "hardcore") for c in e.get(k) or []]
    cands = cands + tops_cards
    report_names = {c["name"] for c in cands}
    owner: dict[str, set[str]] = {}
    for n in set(vocabulary) | report_names:
        for a in _aliases(n):
            owner.setdefault(a, set()).add(n)
    times: dict[str, set[str]] = {n: set() for n in report_names}
    for c in cands:
        start, end = c["window"].split("〜")
        times[c["name"]] |= {_hm(start), _hm(end[:5])} | ({_hm(c["best_time"])} if c["best_time"] is not None else set())
    all_times = set().union(*times.values()) if times else set()
    counts = {len(course["candidates"]) for course in report["courses"]}
    nights = {c["date"] for c in cands}
    for course in report["courses"]:
        for d in nights:
            counts.add(sum(1 for c in course["candidates"] if c["date"] == d))
    counts |= {sum(1 for c in cands if c["date"] == d) for d in nights} | {len(cands)}
    hours = {float(re.match(r"(\d+(?:\.\d+)?)", m["detail"]).group(1)) for m in report["moon"].values()
             if re.match(r"\d", m["detail"])}
    hours |= {h for h in (_window_hours(c["window"]) for c in cands) if h is not None}
    hours |= {c["clear_hours"] for c in cands if c.get("clear_hours") is not None}  # 星空・星座モードのカードの晴れ間
    pcts = {float(c["obstruction_pct"]) for c in cands if c.get("obstruction_pct") is not None}
    pcts |= {float(c["clear_sky_pct"]) for c in cands if c.get("clear_sky_pct") is not None}
    for course in report["courses"]:
        for x in _PCT_RE.finditer(course.get("weather_note") or ""):
            pcts |= {float(g) for g in x.groups() if g}
    pcts |= {float(x) for course in report["courses"] for x in re.findall(r"(\d+)\s*%以下", course.get("condition_note") or "")}
    kms = {c["distance_km"] for c in cands} | {250}
    alrs = {round(c["alr"], 2) for c in cands}

    errors = []
    for i, v in enumerate(commentary["verdict"]):
        for field in ("title", "body"):
            where = f"verdict[{i}].{field}"
            text = v[field]
            for sentence in re.split(r"(?<=[。!?])", text):
                found = set()  # この文で言及された地点(レポートの地点名に解決できたもの)
                for alias in sorted(owner, key=len, reverse=True):
                    if alias in sentence:
                        resolved = owner[alias]
                        if not resolved & report_names:
                            errors.append(f"{where}: 地点「{alias}」はレポートの候補にありません")
                        else:
                            found |= resolved & report_names
                for m in _TIME_RE.finditer(sentence):
                    t_ = _hm(f"{m.group(1)}:{m.group(2)}")
                    if t_ not in all_times:
                        errors.append(f"{where}: 時刻 {t_} はどの候補の見頃・狙い目にもありません")
                    elif len(found) == 1 and t_ not in times[next(iter(found))]:
                        errors.append(f"{where}: 時刻 {t_} は「{next(iter(found))}」の見頃・狙い目ではありません"
                                      f"({'/'.join(sorted(times[next(iter(found))]))})")
            for m in _COUNT_RE.finditer(text):
                if int(m.group(1)) not in counts:
                    errors.append(f"{where}: 件数「{m.group(0)}」はレポートの件数({'/'.join(map(str, sorted(counts)))})のどれとも違います")
            for m in _HOURS_RE.finditer(text):
                if not any(abs(float(m.group(1)) - h) < 0.05 for h in hours):
                    errors.append(f"{where}: 「{m.group(0)}」は無月時間・見頃の長さ({'/'.join(map(str, sorted(hours)))})のどれとも違います")
            for m in _PCT_RE.finditer(text):
                for g in (x for x in m.groups() if x):
                    if float(g) not in pcts:
                        errors.append(f"{where}: {g}% は候補の雲量・気象メモの%と一致しません")
            for m in _KM_RE.finditer(text):
                if int(m.group(1)) not in kms:
                    errors.append(f"{where}: 「{m.group(0)}」はどの候補の東京からの距離とも違います")
            for m in _MAG_RE.finditer(text):
                errors.append(f"{where}: 「{m.group(0)}」は書けません(レポートに空の明るさの等級は無い。相対指数ALRで書く)")
            for m in _ALR_RE.finditer(text):
                if round(float(m.group(1)), 2) not in alrs:
                    errors.append(f"{where}: ALR {m.group(1)} はどの候補の値とも違います")
    _need(not errors, "verdict が候補データと食い違います:\n  - " + "\n  - ".join(dict.fromkeys(errors)))


def load_commentary(path: Path | None) -> dict | None:
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CommentaryError(f"{path} がありません") from None
    except (OSError, ValueError) as e:
        raise CommentaryError(f"{path} を読めません({e})") from None
    return validate_commentary(data)


def load_access_notes(path: Path) -> dict[str, str]:
    """access_check_notes.json の notes を返す。ファイルが無ければ注記なし。壊れていれば CommentaryError。"""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CommentaryError(f"{path} を読めません({e})") from None
    _need(isinstance(data, dict) and data.get("schema") == ACCESS_NOTES_SCHEMA,
          f"{path.name}: schema が {ACCESS_NOTES_SCHEMA!r} でない")
    notes = data.get("notes")
    _need(isinstance(notes, dict) and all(_is_str(k) and _is_str(v) for k, v in notes.items()),
          f"{path.name}: notes が {{地点名: 注記}} の形でない")
    return notes


# --- 描画 -------------------------------------------------------------------------------------

def esc(s) -> str:
    return html.escape(str(s), quote=True)


FOOTER_SUMMARY = "出典・データについて"
MAX_BYTES = 2_500_000      # 1 ファイルの上限(biyori-concierge docs/page-style.md 7 章。2026-12-24 に 1_500_000 から上げた。generate_report と同じ値)
MAX_DATA_URIS = 150


def page_weight(page: str) -> tuple[int, int]:
    """→ (UTF-8 のバイト数, data: URI の数)。"""
    return len(page.encode("utf-8")), len(re.findall(r'(?:src|href)="data:', page))
_OWN_OK = re.compile(r'</?(?:br|small|strong|b|em|code|span)>|<a href="https?://[^"<>\s]*">|</a>')


def own_fragment(s: str) -> str:
    """レポート(自分たちの generate_report.py の出力)から写した HTML の断片。決まったタグ(a・br・small など)だけで、
    属性に on…= や javascript: が無く、a の href が http(s) のときだけ HTML のまま通す。それ以外は文字として escape する
    (2026-12-20 指示書 biyori-auto 第1部の 8: レポートのファイルが書き換えられていても、スクリプトを持ち込ませない)。
    タグは決まった形そのものだけを認める(属性の中に > を入れて抜ける書き方も、形が違うので文字になる)。"""
    rest = _OWN_OK.sub("", s or "")                       # 決まった形のタグ(属性なし、a は href="http(s)://…" だけ)を除いて
    return esc(s) if ("<" in rest or ">" in rest) else s   # ほかに < > が残れば、全体を文字にする


def _safe_url(u: str) -> str:
    return u if re.match(r"https?://", u) else "#"


def _generate_report():
    """generate_report を読む(約0.7秒)。天気図の解説の検証と離島の定義を、複製せずここから使う。"""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import generate_report as gr
    return gr


def _islands() -> set[str]:
    """離島の市町村の名前と、離島の地点の名前。離島の定義は気軽コースの除外リストを正とする。"""
    gr = _generate_report()
    return set(gr.CASUAL_EXCLUDED_MUNICIPALITIES) | set(gr.CASUAL_EXCLUDED_ISLAND_NAMES)


def card_tags(c: dict, course_id: str, casual_names: set[str], islands: set[str], notes: dict[str, str]) -> list[tuple[str, str]]:
    # 星空・星座モードはスコアが無い(None)ので、スコアのタグを出さない
    tags = ([] if c["score"] is None else [("", f"スコア {c['score']}")]) + [("", f"東京から直線{c['distance_km']}km")]
    if course_id == "hardcore" and c["name"] not in casual_names:
        if c["distance_km"] > FAR_KM:
            tags.append(("far", f"遠征圏(東京から{FAR_KM}km超)"))
        if c["municipality"] in islands or c["name"] in islands:
            tags.append(("warn", "離島(フェリー)"))
    if c.get("position_note"):      # 位置が確かでない印(2027-01-02)。注意ではないので目立たせない
        tags.append(("", c["position_note"]))
    for key in ("access_note", "winter_note", "site_note"):     # 登山が必要・冬山・地点ごとの注意(レポートのカードにあるものだけ)
        if c.get(key):
            tags.append(("warn", c[key]))
    if c["name"] in notes:
        tags.append(("warn", "アクセス要確認"))
    return tags


def _lp_row(c: dict) -> str:
    """カードの光害の欄(相対指数ALRと順位)。"""
    rank = f"暗い方から{esc(c['alr_rank_pct'])}%・" if c["alr_rank_pct"] is not None else ""
    return (f"<div><dt>光害(相対指数)</dt><dd>ALR {c['alr']:.2f}"
            f"<small>({rank}小さいほど暗い・絶対値ではない)</small></dd></div>")


def _when(c: dict) -> str:
    """見頃の括弧。天の川モードは「狙い目」、星空・星座モード(狙い目が無い)はレポートと同じ「晴れ間 N時間」。"""
    if c["best_time"] is None:
        return esc(f"(晴れ間 {c['clear_hours']:.1f}時間)")
    return f"(狙い目 {esc(c['best_time'])})"


# 2026-12-12 朝: 地図の雲の段階(cloud_level)。2026-12-12 昼(利用者の決定 1): 先の夜は「少ない」だけなので、文は 1 つ
FAR_CLOUD_TEXT = {"少ない": "雲が少ない予報"}


def _far_cloud_rows(c: dict, pct: str) -> str:
    """先の夜のカードの雲の行。雲で選んだ夜(cloud_level がある)は、地図の雲の段階と値だけを出す
    (2026-12-12 昼。利用者の決定 3: 地図の雲と数字が食い違うので、参考晴天率は出さない)。
    cloud_level が無い(雲で絞り込んでいない夜・前のレポート)は今までと同じ 1 行。"""
    if c.get("cloud_level") is None:
        return f'<div><dt>参考晴天率</dt><dd>{esc(pct)}<small>(粗い予報。足切りには使っていません)</small></dd></div>'
    return (f'<div><dt>地図の雲</dt><dd>{esc(FAR_CLOUD_TEXT.get(c["cloud_level"], c["cloud_level"]))}'
            f'<small>(粗い予報。約{esc(c.get("cloud_pct"))}%)</small></dd></div>')


FAR_TAG = "先の夜(粗い予報・ECMWF)"     # 2026-12-20: 予報の確かさの印(黄色系)。先の夜のカードに付ける
# 2026-12-20: カードの下の 1 行(ページの共通の決まり 4。日付はレポートの生成日)。共通の決まりの形は「○月○日時点」だが、
# このページには「ページに月の語を出さない」テスト(tests/test_weekend_page_nights.py の test_no_month_in_the_safety_text)があるため、
# 期待値を変えずに「12/19時点」の形にした(報告書の決めてほしいこと)
SRC_LINE = "{m}/{d}時点 ・ ホシビヨリ(予報: Open-Meteo)"


def src_line(generated) -> str:
    """カードの下の「○月○日時点 ・ 発信元」(レポートの生成日時から)。"""
    return f'<p class="srcline">{esc(SRC_LINE.format(m=generated.month, d=generated.day))}</p>' if generated else ""


def render_card(c: dict, rank: int, course_id: str, casual_names, islands, notes, src: str = "") -> str:
    tags ="".join(f'<span class="tag {cls}">{esc(t)}</span>' for cls, t in card_tags(c, course_id, casual_names, islands, notes))
    check = f'<p class="check">{esc(notes[c["name"]])}</p>' if c["name"] in notes else ""
    if c.get("kind") == "ecmwf":
        # 2026-12-12: 先の夜(ECMWF)のカード。見頃・雲量の代わりに、レポートの 3 段目と同じ「晴れれば … にチャンス」と参考晴天率
        pct = "データなし" if c.get("clear_sky_pct") is None else f"約{c['clear_sky_pct']}%"
        tags = f'<span class="tag fc">{esc(FAR_TAG)}</span>' + tags
        return f"""
    <article class="card small">
      <div class="rank">{esc(rank)}</div>
      <div class="body">
        <h4>{esc(c['name'])}<span class="muni">（{esc(c['municipality'])}）</span></h4>
        <div class="tags">{tags}</div>
        <dl>
          <div><dt>晴れれば</dt><dd>{esc(c['window'])} にチャンス</dd></div>
          {_far_cloud_rows(c, pct)}
          {_lp_row(c)}
        </dl>
        {check}
        <a class="map" href="{esc(_safe_url(c['maps_url']))}" target="_blank" rel="noopener">📍 Googleマップ</a>
        {src}
      </div>
    </article>"""
    return f"""
    <article class="card">
      <div class="rank">{esc(rank)}</div>
      <div class="body">
        <h4>{esc(c['name'])}<span class="muni">（{esc(c['municipality'])}）</span></h4>
        <div class="tags">{tags}</div>
        <dl>
          <div><dt>見頃</dt><dd>{esc(c['window'])}{_when(c)}</dd></div>
          <div><dt>雲量(全天平均)</dt><dd>{esc(c['obstruction_pct'])}%</dd></div>
          {_lp_row(c)}
        </dl>
        {check}
        <a class="map" href="{esc(_safe_url(c['maps_url']))}" target="_blank" rel="noopener">📍 Googleマップ</a>
        {src}
      </div>
    </article>"""


def one_map(report: dict) -> bool:
    """レポートの星空レーダーが 1 枚(目印 course=all。2026-12-11)か。2 枚だったときの古いレポートは False。"""
    return any(r["course"] == "all" for r in report.get("radars") or [])


NIGHT_EMPTY = report_map.NIGHT_EMPTY   # 2026-12-12: 夜ごとの上位があるレポートで、その夜に条件を通った地点が無いとき
NIGHT_NOT_EXAMINED = "この夜は、予報の範囲の外か暗い時間帯が無いため、地点を調べていません。"
FAR_CARDS_NOTE = ("この夜は先の予報(粗い予報)なので、雲では絞り込んでいません。"
                  "並びは光害と月の条件の順で、参考晴天率は目安です(レポートの計画用カレンダーと同じ)。")
# 2026-12-12 朝(利用者の決定): 先の夜を雲で選んだ夜(night_tops の "cloud")の 1 行。雲で選べなかった夜は FAR_CARDS_NOTE のまま
FAR_CARDS_NOTE_CLOUD = ("先の夜は、粗い予報(ECMWF)の雲が少ない地点だけから選んでいます。"
                        "並びは光害と月の条件の順です。先の予報なので、雲の出方は変わりやすいです。")


# 2026-12-27(本人の指示): 硬派コースの番号が前後するときの 1 行(generate_report.NUMBER_NOTE と同じ文)
NUMBER_NOTE = ("番号は地図と同じです。気軽コースにも入っている地点は、気軽コースの番号で出ています。"
               "並びは上からおすすめ順です。")


def render_course_block(course: dict, night: date, top: int, casual_names, islands, notes, use_rank: bool = False,
                        tops: dict | None = None, src: str = "") -> str:
    """use_rank: カードの番号をレポートの番号(1 枚の地図の通しの番号。地図のピンと同じ)にする。無ければ夜ごとに 1, 2, …
    tops(2026-12-12): レポートの夜ごとの上位(parse_night_tops)。あれば、カードはその夜の中の上位(番号はその夜の地図のピンと同じ)。"""
    icon = "🚗" if course["id"] == "casual" else "🏔"
    label = "気軽コース" if course["id"] == "casual" else "硬派コース"
    head = f"<h3>{icon} {esc(label)}</h3><p class=\"note\">{esc(course['condition_note'])}</p>"
    if tops is not None:
        entry = tops.get(night.isoformat())
        if entry is None:
            return head + f'<p class="empty">{esc(NIGHT_NOT_EXAMINED)}</p>'
        cards = (entry.get(course["id"]) or [])[:top]
        if not cards:
            return head + f'<p class="empty">{esc(NIGHT_EMPTY)}</p>'
        far = (f'<p class="note">{esc(FAR_CARDS_NOTE_CLOUD if entry.get("cloud") else FAR_CARDS_NOTE)}</p>'
               if entry.get("kind") == "ecmwf" else "")
        shared = {c["name"] for c in entry.get("casual") or []} if use_rank and course["id"] == "hardcore" else set()
        if any(c["name"] in shared for c in cards):
            far += f'<p class="note">{esc(NUMBER_NOTE)}</p>'
        body = "".join(render_card(c, c["rank"], course["id"], casual_names, islands, notes, src) for c in cards)
        memo = ""
        if course["id"] == "casual" and course["weather_note"] and entry.get("kind") != "ecmwf":
            memo = f'<p class="note">気象メモ(レポート全期間): {esc(course["weather_note"])}</p>'
        return head + far + f'<div class="grid">{body}</div>' + memo
    cards = [c for c in course["candidates"] if c["date"] == night.isoformat()][:top]
    if not cards:
        n = len(course["candidates"])
        extra = f" {esc(course['empty_note'])}" if course["empty_note"] and not course["candidates"] else ""
        return head + f'<p class="empty">この夜の上位{n}件に入った地点はありません。{extra}</p>'
    body = "".join(render_card(c, c["rank"] if use_rank else i, course["id"], casual_names, islands, notes, src)
                   for i, c in enumerate(cards, 1))
    memo = ""
    if course["id"] == "casual" and course["weather_note"]:
        memo = f'<p class="note">気象メモ(レポート全期間): {esc(course["weather_note"])}</p>'
    return head + f'<div class="grid">{body}</div>' + memo


def render_night(night: date, report: dict, top: int, casual_names, islands, notes) -> str:
    moon = report["moon"].get(night)
    if moon:
        moon_html = f'<span class="moon">{esc(moon["icon"])} 無月 {esc(moon["detail"])}</span>'
        if moon["detail"].endswith("なし"):
            moon_html = f'<span class="moon">{esc(moon["icon"])} {esc(moon["detail"])}</span>'
    else:
        moon_html = '<span class="moon">月の情報はレポートにありません</span>'
    blocks = "".join(render_course_block(c, night, top, casual_names, islands, notes, one_map(report), report.get("night_tops"),
                                         src_line(report.get("generated")))
                     for c in report["courses"])
    return f'<h2>{esc(night_name(night))}({night.month}/{night.day}) {moon_html}</h2>{blocks}'


TABLE_EMPTY = "この夜の候補はありません。"


def table_rows(report: dict, course: dict, nights: list[date]) -> list[dict]:
    """一覧に出す地点(2026-12-12): ページの夜の地点だけ。夜ごとの上位があるレポートは、カードと同じもの(夜の順・その夜の順位順)。
    無い(前の)レポートは、レポートの一覧からページの夜の地点だけ(レポートの順位順)。"""
    tops = report.get("night_tops")
    if tops is not None:
        return [c for d in nights for c in (tops.get(d.isoformat()) or {}).get(course["id"]) or []]
    want = {d.isoformat() for d in nights}
    return [c for c in course["candidates"] if c["date"] in want]


def _table_cloud(k: dict) -> str:
    """一覧の雲の欄。先の夜(雲の段階で選んだ地点)はカードと同じ段階と値、参考晴天率だけの地点はその値。"""
    if k.get("obstruction_pct") is not None:
        return f"{esc(k['obstruction_pct'])}%"
    if k.get("cloud_level") is not None:
        return f"{esc(FAR_CLOUD_TEXT.get(k['cloud_level'], k['cloud_level']))}<small>(粗い予報。約{esc(k.get('cloud_pct'))}%)</small>"
    if k.get("clear_sky_pct") is not None:
        return f"参考晴天率 約{esc(k['clear_sky_pct'])}%"
    return "データなし"


def render_table(report: dict, nights: list[date]) -> str:
    parts = []
    stars = report.get("target") == "stars"  # 星空・星座モードはスコアが無いので、スコアの列を出さない
    score_th = "" if stars else "<th>スコア</th>"

    def score_td(k: dict) -> str:
        return "" if stars else f"<td>{esc(k['score'])}</td>"
    for c in report["courses"]:
        label = "気軽コース" if c["id"] == "casual" else "硬派コース"
        rows_data = table_rows(report, c, nights)
        if not rows_data:
            parts.append(f"<h3>{esc(label)}</h3><p class=\"empty\">{esc(TABLE_EMPTY)}</p>")
            continue
        rows = "".join(
            f"<tr><td>{esc(k['rank'])}</td>"
            f"<td><a href=\"{esc(_safe_url(k['maps_url']))}\" target=\"_blank\" rel=\"noopener\">{esc(k['name'])}</a>"
            f"<small>{esc(k['municipality'])}</small></td>"
            f"<td>{esc(_short_date(k['date']))}</td><td>{esc(k['window'])}</td><td>{_table_cloud(k)}</td>"
            f"<td>{float(k['alr']):.2f}</td><td>{esc(k['distance_km'])}km</td>{score_td(k)}</tr>"
            for k in rows_data)
        parts.append(f"""<h3>{esc(label)}(このページの夜 {len(rows_data)}件)</h3>
<div class="tablewrap"><table>
<thead><tr><th>順位</th><th>地点</th><th>日付</th><th>見頃</th><th>雲量</th><th>光害(相対指数)<br>ALR</th><th>東京から</th>{score_th}</tr></thead>
<tbody>{rows}</tbody></table></div>""")
    return ('<h2>全候補の一覧</h2><details open><summary>このページの夜にレポートに載った全件(夜の順・レポートの順位順)</summary>'
            + "".join(parts) + "</details>")


def _short_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return day_label(d)


def render_verdict(commentary: dict | None) -> str:
    if commentary is None:
        return '<p class="note">解説(結論)は未作成です。</p>'
    boxes = "".join(
        f'<div class="box {v["tone"] if v["tone"] != "neutral" else ""}"><h3>{esc(v["title"])}</h3><p>{esc(v["body"])}</p></div>'
        for v in commentary["verdict"])
    return f'<div class="verdict">{boxes}</div>' if boxes else ""


def weather_status(report: dict, now: datetime, path: Path | None = None, root: Path | None = None) -> dict:
    """天気図の解説の状態を返す。有効(generate_report._valid_commentary が通り、かつレポートが示す天気図と一致)なら
    valid=True と本文・based_on・画像パス。それ以外は valid=False と、理由(reason)・最終更新(based_on があれば)。"""
    gr = _generate_report()
    path = path or gr.WEATHER_MAP_COMMENTARY_PATH
    root = root or WEATHER_ROOT
    valid = gr._valid_commentary(now, path, root)
    if valid is None:
        _, based_on, _ = gr.load_weather_map_commentary(path, root)
        return {"valid": False, "based_on": based_on,
                "reason": "解説が無効(ファイル無し・schema /2 でない・期限切れ・画像の不備のいずれか)"}
    text, based_on, images = valid
    wmap = report.get("wmap")
    if wmap is None:
        return {"valid": False, "based_on": based_on, "reason": "レポートに地上天気図がない(解説との対応を確認できない)"}
    rels = [Path(p).resolve().relative_to(Path(root).resolve()).as_posix() for p in images]
    stamp = based_on.astimezone(JST).strftime("%Y-%m-%d %H:%M")
    if wmap["fetched"] != stamp or wmap["srcs"] != rels:
        return {"valid": False, "based_on": based_on,
                "reason": f"レポートの天気図(取得 {wmap['fetched']})と解説(based_on {stamp})の時刻または画像が食い違う"}
    return {"valid": True, "based_on": based_on, "text": text, "images": images, "reason": ""}


_WEATHER_STEP_LABELS = {"now": "実況", "plus24h": "24時間後の予想", "plus48h": "48時間後の予想"}


def render_weather(status: dict) -> str:
    """generate_report.render_weather_map_section と同じ形(3枚の図・取得時刻・解説・出典)。画像は自己完結のため埋め込む。"""
    if not status["valid"]:
        based_on = status.get("based_on")
        suffix = f"(最終更新 {based_on.astimezone(JST).strftime('%Y-%m-%d %H時')})" if based_on else ""
        return f'<h2>天気の概況</h2><p class="note">天気図の解説は未更新のため表示していません{esc(suffix)}</p>'
    import base64
    cards = []
    for step, p in zip(_WEATHER_STEP_LABELS, status["images"]):
        label = _WEATHER_STEP_LABELS[step]
        data = base64.b64encode(Path(p).read_bytes()).decode("ascii")
        cards.append(f'<figure class="wmap-card"><img src="data:image/png;base64,{data}" '
                     f'alt="JMA地上天気図({esc(label)})" loading="lazy"><figcaption>{esc(label)}</figcaption></figure>')
    stamp = status["based_on"].astimezone(JST).strftime("%Y-%m-%d %H:%M")
    return ('<h2>天気の概況</h2><div class="box"><h3>地上天気図(気象庁)</h3>'
            f'<div class="wmap-row">{"".join(cards)}</div>'
            f'<p class="note">天気図の取得時刻: {esc(stamp)}</p>'
            f'<p class="wmap-text">{esc(status["text"])}</p>'
            f'<p class="note">{esc(stamp)} 取得の天気図をもとに記述した解説です。</p>'
            f'<p class="note">{esc(WEATHER_SOURCE)}</p></div>')


def render_extra(commentary: dict | None) -> str:
    if commentary is None or not commentary["extra_notes"]:
        return ""
    return '<h2>補足</h2><ul>' + "".join(f"<li>{esc(x)}</li>" for x in commentary["extra_notes"]) + "</ul>"


def render_checklist(report: dict, has_notes: bool) -> str:
    gen = report["generated"].strftime("%Y-%m-%d %H:%M")
    access = ("カードに「アクセス要確認」と付いた地点は、夜間の通行・運行・入園の可否がデータに反映されていない可能性があります。"
              "注記は出発前に確認を促すもので、確認済みの情報ではありません。" if has_notes else
              "夜間の通行・運行・入園の可否は、データに反映されていない可能性があります。出発前に道路情報・運行情報を確認してください。")
    rows = [
        ("予報の更新", f"このページは{esc(gen)} JST生成のレポートに基づく予報です。出発前に、雲量・天気図・衛星画像を更新してください。"),
        ("アクセス", esc(access)),
        ("雲量の見方", "全天の平均です。数%でも、見たい方角に雲がかかる夜があります。"),
        ("寒さ・安全", "標高の高い地点は、平地より大きく冷え込みます。冬は路面の凍結にも注意してください。人気のない道・林道は、単独行動を避け、帰りの時刻と連絡手段を決めておいてください。"),
    ]
    trs = "".join(f"<tr><th scope=\"row\">{a}</th><td>{b}</td></tr>" for a, b in rows)
    return f'<h2>出かける前に確認すること</h2><div class="tablewrap"><table class="plain">{trs}</table></div>'


CSS = """
:root { --bg:#f6f7fb; --fg:#1b2030; --muted:#5b6478; --card:#ffffff; --line:#dde1ec; --accent:#2E3A6B; --warn:#B5452F; --warnbg:#FBEDE8; --good:#1c7a4a; --goodbg:#e7f6ee; --fc:#7A5A00; --fcbg:#FFF4D6; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#0f1320; --fg:#e6e9f2; --muted:#9aa3b8; --card:#171c2e; --line:#2a3150; --accent:#9AA8E0; --warn:#F0A08C; --warnbg:#3A1F1A; --good:#7fd8a6; --goodbg:#132a1f; --fc:#E8C766; --fcbg:#2E2610; } }
:root[data-theme="dark"] { --bg:#0f1320; --fg:#e6e9f2; --muted:#9aa3b8; --card:#171c2e; --line:#2a3150; --accent:#9AA8E0; --warn:#F0A08C; --warnbg:#3A1F1A; --good:#7fd8a6; --goodbg:#132a1f; --fc:#E8C766; --fcbg:#2E2610; }
/* 2026-12-20(ページの共通の決まり。biyori-concierge docs/page-style.md): 星の色 #2E3A6B・注意は赤系・予報の確かさ(先の夜・ECMWF だけ)は黄色系・
   先の夜のカードは小さく・カードの下に「時点 ・ 発信元」・出典は折りたたむ */
.tag.fc { color:var(--fc); background:var(--fcbg); border-color:var(--fc); }
.box.fc { background:var(--fcbg); border-color:var(--fc); }   /* 結論の箱の tone fc(予報の確かさ。2026-12-20) */
.card.small { padding:8px 12px; font-size:.9rem; }
.card.small h4 { font-size:1rem; }
.srcline { font-size:.78rem; color:var(--muted); margin:.4em 0 0; }
footer details summary { cursor:pointer; font-weight:600; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.7 system-ui,"Hiragino Sans","Yu Gothic UI",Meiryo,sans-serif; }
main { max-width:980px; margin:0 auto; padding:24px 16px 64px; }
h1 { font-size:1.7rem; margin:.2em 0; }
h2 { font-size:1.25rem; margin:2em 0 .6em; padding-bottom:.3em; border-bottom:2px solid var(--line); }
h3 { font-size:1.05rem; margin:1.4em 0 .5em; }
p, li { margin:.4em 0; }
.lead { color:var(--muted); }
.stale { background:var(--warnbg); border:1px solid var(--warn); color:var(--warn); border-radius:10px; padding:10px 14px; font-weight:600; }
.moon { font-size:.9rem; font-weight:400; color:var(--muted); margin-left:.6em; }
.verdict { display:grid; gap:12px; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); margin:18px 0; }
.box { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
.box.good { background:var(--goodbg); border-color:var(--good); }
.box.warn { background:var(--warnbg); border-color:var(--warn); }
.box h3 { margin:.1em 0 .3em; }
.grid { display:grid; gap:12px; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); }
.card { display:flex; gap:12px; background:var(--card); border:1px solid var(--line); border-radius:12px; padding:12px 14px; }
.rank { flex:none; width:2em; height:2em; border-radius:50%; background:var(--accent); color:#fff; display:grid; place-items:center; font-weight:700; }
.body { min-width:0; flex:1; }
h4 { margin:.1em 0 .3em; font-size:1.05rem; }
.muni { font-weight:400; color:var(--muted); font-size:.9em; }
.tags { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px; }
.tag { font-size:.78rem; padding:1px 8px; border-radius:99px; border:1px solid var(--line); color:var(--muted); }
.tag.far { color:var(--accent); border-color:var(--accent); }
.tag.warn { color:var(--warn); border-color:var(--warn); }
dl { margin:.2em 0; } dl div { display:flex; gap:8px; } dt { flex:none; width:8.5em; color:var(--muted); font-size:.88rem; } dd { margin:0; } dd small { color:var(--muted); margin-left:4px; }
.check { font-size:.86rem; color:var(--warn); margin:.4em 0; }
.map { font-size:.9rem; color:var(--accent); text-decoration:none; } .map:hover { text-decoration:underline; }
.tablewrap { overflow-x:auto; }
table { border-collapse:collapse; width:100%; min-width:640px; background:var(--card); border:1px solid var(--line); }
table.plain { min-width:0; }
th, td { text-align:left; padding:8px 12px; border-bottom:1px solid var(--line); vertical-align:top; } th { background:var(--bg); font-size:.9rem; }
td small { display:block; color:var(--muted); }
summary { cursor:pointer; color:var(--muted); margin:.4em 0; }
.note { font-size:.88rem; color:var(--muted); }
.wmap-row { display:grid; gap:10px; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); }
.wmap-card { margin:0; } .wmap-card img { width:100%; height:auto; border:1px solid var(--line); border-radius:8px; background:#fff; }
.wmap-card figcaption { font-size:.85rem; color:var(--muted); text-align:center; }
.empty { color:var(--muted); background:var(--card); border:1px dashed var(--line); border-radius:10px; padding:10px 14px; }
footer { margin-top:3em; font-size:.82rem; color:var(--muted); border-top:1px solid var(--line); padding-top:1em; }
a { color:var(--accent); }
"""


# --- 星空レーダー(2026-12-11。利用者の決定 2026-12-10) ------------------------------------------------
# レポート(--map real)の地図を、目印でそのまま取り出して載せる(数値・マス・文を作り直さない)。
# 2026-12-12: ページの夜だけを残し(report_map.only_nights)、地点のある最初のページの夜で開く。
RADAR_MISSING = "このレポートには星空レーダーがありません。`generate_report.py --map real` で作り直すと、週末ページにも出ます。"
RADAR_OUT_OF_RANGE = "星空レーダー(雲つきの地図)は、今日からおよそ 3 晩先までの夜だけ描けます。このページの夜は、まだ範囲の外です。"
RADAR_COURSE_NONE = "{label}の地図には、このページの夜がありません(一覧の地点がある夜だけを描いています)。"
RADAR_LABELS = {"casual": "🚗 気軽コース", "hardcore": "🏔 硬派コース", "all": ""}   # all: 1 枚の地図(見出しなし。2026-12-11)
RADAR_NIGHT_NOT_LISTED_ALL = "{night}は、気軽・硬派どちらの一覧(全部の夜の上位)にも入った地点が無いため、地図では選べません。"
# 2026-12-11: 地図にあるのに、このページの別の夜が地図に無いとき(例: 一覧の上位が全部土曜に集まり、日曜を選べない)の 1 行
RADAR_NIGHT_NOT_LISTED = "{night}は、この一覧(全部の夜の上位 {n} 件)に入った地点が無いため、地図では選べません。"
RADAR_NIGHT_OUT_OF_RANGE = "{night}は、まだ雲つきの地図を描ける範囲(今日からおよそ 3 晩先まで)の外のため、地図では選べません。"
# 2026-12-12: 夜ごとの上位があるレポート(予報のある全部の夜を描く)で、地図に無い夜の 1 行
RADAR_NIGHT_NO_FORECAST = "{night}は、予報の範囲の外か暗い時間帯が無いため、地図では選べません。"
RADAR_NO_FORECAST = "このページの夜は、まだ予報の範囲の外のため、星空レーダーでは選べません。"
# 地図のかたまりが使う色の名前を、このページの色に結び付ける(この節の中だけ。ページの CSS は変えない)
RADAR_CSS = (".wk-radar{--text-muted:var(--muted);--border:var(--line);--surface:var(--card);--surface-alt:var(--bg);"
             "--accent-soft:rgba(46,58,107,.12)}"
             ".wk-radar-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:18px;align-items:start}"
             ".wk-radar-grid h3{margin:0 0 6px}")


def radar_missing_nights(report: dict, course_id: str, map_nights: list[date], nights: list[date]) -> list[str]:
    """このページの夜のうち、そのコースの地図に無い夜の理由の 1 行(2026-12-11)。地図の夜は一覧の地点がある夜だけなので、
    その夜にこのコースの一覧の地点が無ければ「一覧に入った地点が無い」、あれば「描ける範囲の外」。"""
    if course_id == "all":
        course = {"candidates": [c for x in report.get("courses") or [] for c in x["candidates"]]}
    else:
        course = next((c for c in report.get("courses") or [] if c["id"] == course_id), None)
    if course is None:
        return []
    out = []
    for d in nights:
        if d in map_nights:
            continue
        name = f"{night_name(d)}({d.month}/{d.day})"
        if report.get("night_tops") is not None:      # 2026-12-12: 地図は予報のある全部の夜を描くので、無いのは範囲の外の夜だけ
            out.append(RADAR_NIGHT_NO_FORECAST.format(night=name))
            continue
        listed = any(c["date"] == d.isoformat() for c in course["candidates"])
        if listed:
            out.append(RADAR_NIGHT_OUT_OF_RANGE.format(night=name))
        elif course_id == "all":
            out.append(RADAR_NIGHT_NOT_LISTED_ALL.format(night=name))
        else:
            out.append(RADAR_NIGHT_NOT_LISTED.format(night=name, n=len(course["candidates"])))
    return out


_MAP_HEADING_RE = re.compile(r'<h4 class="hmap-h">[^<]*</h4>')


def without_map_heading(part: str) -> str:
    """地図の中の見出し(<h4 class="hmap-h">星空レーダー</h4>)を外す(2026-12-12)。週末ページは節の <h2> に同じ名前が
    あり、見出しが 2 段重なるため。説明の 1 行(hmap-tag)・図の <title> は残す。レポート本体と asked_night の地図は変えない。"""
    return _MAP_HEADING_RE.sub("", part, count=1)


def radar_start(part: str, keep: list[int]) -> int:
    """最初に開く夜(keep の中の添字。2026-12-12): ページの夜のうち、一覧の地点(ボタンの数)が 1 か所以上ある最初の夜。
    どの夜も 0 か所なら、ページの最初の夜。登山レーダーの「行ける山が 1 座以上ある最初の日」と同じ考え。"""
    return next((j for j, i in enumerate(keep) if (report_map.night_count(part, i) or 0) > 0), 0)


def render_radar(report: dict, nights: list[date]) -> str:
    """星空レーダーの節。レポートに地図が無ければ ""(ページは今までと同じ)。
    ページの夜が地図に 1 つも無ければ、地図を載せずに 1 行。
    地図はあるが、このページのほかの夜がそのコースの地図に無ければ、地図の下に理由を 1 行ずつ(2026-12-11)。"""
    radars = report.get("radars") or []
    if not radars:
        return ""
    want = set(nights)
    blocks = []
    for r in radars:
        label = RADAR_LABELS.get(r["course"], r["course"])
        keep = [i for i, d in enumerate(r["nights"]) if d in want]   # 2026-12-12: ページの夜だけを地図に残す
        if not keep:
            blocks.append(f'<div><h3>{esc(label)}</h3><p class="note">{esc(RADAR_COURSE_NONE.format(label=label[2:]))}</p></div>')
            continue
        why = "".join(f'<p class="note">{esc(t)}</p>' for t in radar_missing_nights(report, r["course"], r["nights"], nights))
        head = f"<h3>{esc(label)}</h3>" if label else ""
        part = without_map_heading(report_map.only_nights(r["html"], keep, radar_start(r["html"], keep)))
        # 地図のかたまりは自分たちの report_map.render の出力(レポートの目印の間だけ。ページの中のスクリプト 1 つと SVG)。
        # 外のファイルを読む印(iframe・外の src・javascript:)があれば、書き換えられたものとして載せない(2026-12-20 第1部の 8)
        if RADAR_FOREIGN.search(part):
            blocks.append(f'<div>{head}<p class="note">{esc(RADAR_REJECTED)}</p></div>')
            continue
        blocks.append(f'<div>{head}{part}{why}</div>')
    if not any(d in want for r in radars for d in r["nights"]):
        return (f'\n<section class="wk-radar"><h2>{esc(report_map.NAME)}</h2>'
                f'<p class="note">{esc(RADAR_NO_FORECAST if report.get("night_tops") is not None else RADAR_OUT_OF_RANGE)}</p></section>')
    return (f'\n<section class="wk-radar"><style>{RADAR_CSS}</style><h2>{esc(report_map.NAME)}</h2>'
            f'<div class="wk-radar-grid">{"".join(blocks)}</div></section>')


# 自分たちの出力かどうかの目印(書き換えの検出)。中身を安全にする仕組みではない
RADAR_FOREIGN = re.compile(r'<iframe|<object|<embed|<link|<(?:img|image|script|source|video|audio)\b[^>]*\ssrc\s*=(?!\s*["\']?data:)|javascript:', re.I)
RADAR_REJECTED = "レポートの地図の形が想定と違うため、地図を載せていません。"


def render_page(report: dict, nights: list[date], top: int, commentary: dict | None, notes: dict[str, str],
                stale_banner: str = "", weather: dict | None = None) -> str:
    casual_names = {c["name"] for c in next(x for x in report["courses"] if x["id"] == "casual")["candidates"]}
    casual_names |= {c["name"] for e in (report.get("night_tops") or {}).values() for c in e.get("casual") or []}
    islands = _islands()
    gen = report["generated"].strftime("%Y-%m-%d %H:%M")
    nights_label = "・".join(day_label(n) for n in nights)
    heading = page_heading(report["generated"].date(), nights)
    title = f"{heading} {nights[0].month}/{nights[0].day}" + (f"-{nights[-1].day}" if len(nights) > 1 else "")
    sections = "".join(render_night(n, report, top, casual_names, islands, notes) for n in nights)
    has_notes = any(c["name"] in notes for crs in report["courses"] for c in crs["candidates"])
    footer = "".join(f"<p>{own_fragment(p)}</p>" for p in report["footer"])   # レポートのフッター(自分たちの generate_report.py の固定文)
    footer = f"<details><summary>{esc(FOOTER_SUMMARY)}</summary>{footer}</details>" if footer else ""   # 出典は折りたたむ(2026-12-20)
    lp_note = f'<p class="note">{esc(rc.BM_NOTE)}空の明るさ(mag/arcsec²)は表示していません。</p>'
    if report.get("target") == "stars":
        lp_note = (f'<p class="note">{esc(rc.STARS_MODE_LABEL)}(星空・星座モードのレポートから作成。'
                   'スコアと狙い目はありません)。</p>') + lp_note
    return f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
<main>
<h1>{esc(heading)} — {esc(nights_label)}の夜</h1>
<p class="lead">hoshibiyoriの探索レポート(生成 {esc(gen)} JST)から作成。<strong>雲量は全天の平均で、方角ごとの雲は分かりません。</strong></p>
{stale_banner}{lp_note}
{render_verdict(commentary)}
{render_weather(weather) if weather is not None else ""}{render_radar(report, nights)}
{sections}
{render_table(report, nights)}
{render_extra(commentary)}
{render_checklist(report, has_notes)}
<footer>{footer}</footer>
</main>
</body>
</html>
"""


# --- CLI --------------------------------------------------------------------------------------

def _iso_date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{s!r} は YYYY-MM-DD の形式で指定してください") from None


def main(argv: list[str] | None = None, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description="今週末の星空撮影ページ(HTML)を report.html から生成する(通信しない)")
    ap.add_argument("--report", type=Path, default=None, help="既定: データ領域の report.html(--target stars なら report_stars.html)")
    ap.add_argument("--target", choices=rc.TARGET_MODES, default=None,
                    help="レポートのモード。stars なら既定の入力を report_stars.html にする。指定したモードとレポートのモードが"
                         "違えば終了コード3(省略時はレポートのヘッダーから見分ける)")
    ap.add_argument("--commentary", type=Path, help="解説JSON(hoshibiyori-weekend-commentary/2: verdict と extra_notes)。無ければ結論は出さない")
    ap.add_argument("--weather-commentary", type=Path, help="天気図の解説(既定: リポジトリ直下の weather_map_commentary.json、schema /2)")
    ap.add_argument("--spots", type=Path, default=ROOT / "stargazing_spots.json", help="verdict の地点名の照合に使う地点マスター")
    ap.add_argument("--access-notes", type=Path, default=ROOT / "access_check_notes.json")
    ap.add_argument("--dates", nargs="+", type=_iso_date, metavar="YYYY-MM-DD", help="夜の開始日。既定は生成日以降の最初の土曜と日曜")
    ap.add_argument("--top", type=int, default=6, help="夜ごと・コースごとのカード件数(既定6)。一覧表はページの夜の全件")
    ap.add_argument("--out", type=Path, help="出力先。既定 out/weekend_stargazing_<最初の夜のYYYYMMDD>.html")
    ap.add_argument("--force", action="store_true", help="出力先が既にあっても上書きする(ユーザーの許可があるときだけ)")
    ap.add_argument("--allow-stale", action="store_true", help="生成日時が今日でなくても、古い旨を明記して出力する")
    args = ap.parse_args(argv)
    if args.top < 1:
        ap.error("--top は1以上")
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    today = (now or datetime.now(JST)).astimezone(JST).date()
    if args.report is None:
        args.report = resolve_data_root(ROOT) / rc.DEFAULT_REPORT_NAMES[args.target or "milkyway"]
    gen_cmd = "py -X utf8 generate_report.py" + (" --target stars" if args.target == "stars" else "")
    if not args.report.is_file():
        print(f"[中止] {args.report} がありません。{gen_cmd} で生成してください"
              "(10〜30分・Open-Meteo約220回。実行前にユーザーの承認を得ること)。", file=sys.stderr)
        return EXIT_STALE
    # メッセージの中のファイルの呼び名(天の川モードは従来どおり「report.html」)
    name = rc.DEFAULT_REPORT_NAMES[args.target or "milkyway"]
    try:
        text = args.report.read_text(encoding="utf-8")
        report = load_report(text)
        name = rc.DEFAULT_REPORT_NAMES[report["target"]] if args.target is None else name
        if args.target is not None and report["target"] != args.target:
            raise rc.ParseError(f"--target {args.target} が指定されましたが、レポートは"
                                f"{'星空・星座モード(stars)' if report['target'] == 'stars' else '天の川モード(milkyway)'}です")
    except rc.ParseError as e:
        print(f"[解析失敗] {name} が想定の構造ではありません: {e}\n"
              "(generate_report.py の構造が変わった可能性があります。推測では埋めません。)", file=sys.stderr)
        return EXIT_PARSE
    gen_date = report["generated"].date()
    stale = gen_date != today
    if stale and not args.allow_stale:
        print(f"[中止] {name} の生成日時 {report['generated']:%Y-%m-%d %H:%M} JST は今日({today})ではないため、"
              "出力しません。再生成する(ユーザーの承認が必要)か、--allow-stale で古い旨つきの出力にしてください。", file=sys.stderr)
        return EXIT_STALE

    try:
        commentary = load_commentary(args.commentary)
        notes = load_access_notes(args.access_notes)
        if commentary is not None:
            check_verdict(commentary, report, load_spot_names(args.spots))
    except CommentaryError as e:
        print(f"[解説JSON不正] {e}", file=sys.stderr)
        return EXIT_COMMENTARY
    for w in (commentary or {}).get("warnings", []):
        print(f"[警告] {w}", file=sys.stderr)
    weather = weather_status(report, (now or datetime.now(JST)).astimezone(JST), args.weather_commentary)
    if not weather["valid"]:
        print(f"[天気図の解説] 未更新として扱います: {weather['reason']}", file=sys.stderr)

    nights = sorted(set(args.dates)) if args.dates else default_dates(gen_date)
    out = args.out or resolve_data_root(ROOT) / "out" / f"weekend_stargazing_{nights[0]:%Y%m%d}.html"
    if out.exists() and not args.force:
        print(f"[中止] {out} は既に存在します。別名にするか --force を付けてください(何も書いていません)。", file=sys.stderr)
        return EXIT_EXISTS

    banner = ""
    if stale:
        banner = (f'<p class="stale">【古いレポートです】生成日時 {esc(report["generated"].strftime("%Y-%m-%d %H:%M"))} JST は今日'
                  f'({esc(today)})ではありません。近日分の予報は更新されている可能性があり、判断の根拠にしないでください。</p>')
    if not report.get("radars"):
        print(RADAR_MISSING, file=sys.stderr)
    page = render_page(report, nights, args.top, commentary, notes, banner, weather)
    size, uris = page_weight(page)
    if size > MAX_BYTES or uris > MAX_DATA_URIS:      # 2026-12-20: 重さの上限(ページの共通の決まり)。出力は止めず、知らせる
        print(f"[警告] ページの重さが上限を超えています({size:,} バイト・data: URI {uris} 個。上限 {MAX_BYTES:,} バイト・{MAX_DATA_URIS} 個)",
              file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"保存しました: {out}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
