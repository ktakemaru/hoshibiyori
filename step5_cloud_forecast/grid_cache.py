"""格子セル単位でOpen-Meteo APIをキャッシュし、同一セルに属する地点間で結果を使い回す。

MSM(jma_msm)とECMWF(ecmwf_ifs025)は、緯度経度が近い地点でも同じ気象格子点の値を
返すことが多い。実測(Open-Meteoへの複数地点問い合わせで座標がどうスナップされるか
を確認)で判明した格子解像度:
- jma_msm    : 緯度0.05度 × 経度0.0625度刻み
- ecmwf_ifs025: 緯度0.25度 × 経度0.25度刻み(名前の025が示す通り)

このモジュールは、候補地点群を上記の格子に丸めてグループ化し、
同一セルに属する地点はAPI呼び出しを1回だけ行い結果を共有する(プロセス内メモリキャッシュ)。

2026-09-06、これに加えてディスクキャッシュを追加した(generate_report.py実行のたびに
毎回555回規模のAPI呼び出しがゼロから発生していたのを解消するため)。DEM標高タイルや
光害タイルと違い、雲量予報は時々刻々と更新される生きたデータのため、無期限キャッシュは
不適切(古い予報を「予報」として出し続けてしまう)。そのためモデルの実際の更新頻度に
合わせた短めのTTL(MSM=3時間、ECMWF=6時間)を設定し、期限切れのキャッシュは
自動的に無視して再取得する。TTLの根拠:
- JMA MSMは気象庁が3時間ごとに新しい初期時刻で計算を行うため、3時間を超えて
  キャッシュを使い続けると「別の初期時刻の予報」を古いまま返すことになる。
- ECMWF IFSは1日2回(00Z/12Z)の更新のため、6時間程度のキャッシュは実用上
  大きな鮮度低下にならない(見込み用途で細かい時間変化まで問わないため)。
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from dataclasses import dataclass, field

from cloud_forecast import ECMWF_MODEL, MSM_MODEL, OpenMeteoDailyLimitError, _fetch_hourly_detailed

GRID_STEP_DEG = {
    MSM_MODEL: {"lat": 0.05, "lon": 0.0625},
    ECMWF_MODEL: {"lat": 0.25, "lon": 0.25},
}

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.append(str(_ROOT))  # リポジトリ直下の hb_paths を見つけるため
from hb_paths import DATA_ROOT  # noqa: E402

_DEFAULT_CACHE_DIR = DATA_ROOT / "step5_cloud_forecast" / "cloud_cache"

# 取得失敗セル率(失敗セル数÷この実行で要求したユニークセル数)がこの値以上なら、
# レポートを出さずに異常終了(終了コード2)する。未満で1件以上の失敗なら警告付きで出力する。
# 値はユーザー承認済みの暫定値(2026-10-12)で、運用しながら調整してよい。
FAILED_CELL_RATE_ABORT = 0.20

# 429 の「1分の上限」(minutely)のときの待ち(2026-11-13)。65秒待って同じセルを取り直す。
# 1回の実行(GridCloudCache 1つ)で合計 MINUTELY_RETRY_MAX 回まで。それを超えたら従来どおり中止(終了コード2)。
MINUTELY_RETRY_WAIT_SEC = 65.0
MINUTELY_RETRY_MAX = 5
# 2026-12-12: 1日の上限(daily)の429で中止したときだけ、中止の文の後ろに足す案内。提供元の1日の区切りはUTCの0時で、
# 日本時間では9時ごろ(見込み。提供元の文書は確かめていない)。「明日」では分かりにくいため。1分・1時間の上限の文は変えない
DAILY_LIMIT_NOTE = "。提供元の1日の区切りはUTCの0時(日本時間の9時ごろ)です。それを過ぎてから試してください"

# モデルの実際の更新頻度に合わせたディスクキャッシュの有効期限(秒)。
CACHE_TTL_SEC = {
    MSM_MODEL: 3 * 3600,
    ECMWF_MODEL: 6 * 3600,
}


@dataclass
class FailedCell:
    model: str
    lat: float
    lon: float
    reason: str


@dataclass
class FetchSummary:
    total_cells: int  # この実行で要求したユニークセル数(成功+失敗、キャッシュヒット含む)
    api_calls: int
    cache_hits: int
    failed: int
    rate_limited: bool
    # 時間の計測(画面表示用。2026-11-12)。キャッシュヒットは数えない。
    fetch_sec: float = 0.0           # 通信にかかった秒数の合計(再試行と、再試行の間の待ちを含む)
    retries: int = 0                 # 再試行した回数(セルごとの「試行の回数 − 1」の合計)
    failed_attempt_sec: float = 0.0  # 失敗した試行(成功する前の失敗も含む)にかかった秒数の合計
    # 2026-11-13: 通信の間隔の調整で待った秒数と、429(1分の上限)で65秒待った回数・秒数。通信(fetch_sec)には含まない
    pacing_sec: float = 0.0
    minutely_waits: int = 0
    minutely_wait_sec: float = 0.0
    # 2026-12-07: この回に使った予報(API で取った分とディスクキャッシュから読んだ分)のうち、いちばん古い取得の時刻(UNIX 秒)。
    # 使った予報が無ければ None。ディスクキャッシュの分はファイルの更新時刻(取得した直後に書くため、取得の時刻と同じ)。
    oldest_fetched_at: float | None = field(default=None, compare=False)   # 回の数の比べ(==)には入れない

    @property
    def wait_sec(self) -> float:
        """間隔の調整の合計(通信の間隔の調整 + 1分の上限の待ち)。"""
        return self.pacing_sec + self.minutely_wait_sec

    @property
    def failed_rate(self) -> float:
        return self.failed / self.total_cells if self.total_cells else 0.0

    @property
    def status(self) -> str:
        """"ok"(失敗なし) / "partial"(警告付きで出力) / "abort"(出力せず終了コード2)。"""
        if self.rate_limited or (self.failed and self.failed_rate >= FAILED_CELL_RATE_ABORT):
            return "abort"
        return "partial" if self.failed else "ok"

    def console_line(self) -> str:
        return (f"取得セル{self.total_cells}件 / API呼び出し{self.api_calls}回 / "
                f"キャッシュヒット{self.cache_hits}回 / 失敗{self.failed}件({self.failed_rate:.1%})"
                f" / 通信 {self.fetch_sec:.1f} 秒(うち失敗の待ち {self.failed_attempt_sec:.1f} 秒・再試行 {self.retries} 回)"
                + self._wait_suffix())

    def _wait_suffix(self) -> str:
        """待ちが起きたときだけ足す(待ちが無いときの画面の出力は従来と同じ)。"""
        if self.wait_sec <= 0 and not self.minutely_waits:
            return ""
        text = f" / 間隔の調整 {self.wait_sec:.1f} 秒"
        if self.minutely_waits:
            text += f"(うち1分の上限の待ち {self.minutely_waits} 回・{self.minutely_wait_sec:.1f} 秒)"
        return text


def timing_line(total_sec: float, summary: FetchSummary) -> str:
    """実行全体の秒数と、通信以外の秒数(全体 − Open-Meteoの通信)を1行で返す(画面表示用。レポートには出さない)。"""
    wait = summary.wait_sec
    if wait <= 0:
        return (f"実行時間の内訳: 全体 {total_sec:.1f} 秒 / Open-Meteoの通信 {summary.fetch_sec:.1f} 秒 / "
                f"通信以外 {total_sec - summary.fetch_sec:.1f} 秒(全体 − 通信)")
    # 待ちが起きたときは、通信・間隔の調整・それ以外に分ける(2026-11-13)
    return (f"実行時間の内訳: 全体 {total_sec:.1f} 秒 / Open-Meteoの通信 {summary.fetch_sec:.1f} 秒 / "
            f"間隔の調整 {wait:.1f} 秒 / "
            f"それ以外 {total_sec - summary.fetch_sec - wait:.1f} 秒(全体 − 通信 − 間隔の調整)")


def grid_cell(lat: float, lon: float, model: str) -> tuple[float, float]:
    """指定モデルの格子解像度で(lat, lon)を丸め、セルを代表する座標を返す。"""
    step = GRID_STEP_DEG[model]
    cell_lat = round(lat / step["lat"]) * step["lat"]
    cell_lon = round(lon / step["lon"]) * step["lon"]
    return (round(cell_lat, 6), round(cell_lon, 6))


def group_points_by_cell(points: list[dict], model: str) -> dict[tuple[float, float], list[dict]]:
    """points([{'name':..,'lat':..,'lon':..}, ...])を格子セルごとにグループ化する。"""
    groups: dict[tuple[float, float], list[dict]] = {}
    for p in points:
        cell = grid_cell(p["lat"], p["lon"], model)
        groups.setdefault(cell, []).append(p)
    return groups


class GridCloudCache:
    """格子セル単位でAPI呼び出し結果をキャッシュするクラス。

    同じセルへの2回目以降の要求はAPIを再度呼ばず、キャッシュ済みの結果を返す。
    1セルにつき1回のAPI呼び出しで、変数指定した予報日数分(forecast_days)を
    まとめて取得するため、複数夜をまたぐ探索でも呼び出し回数は増えない。

    プロセス内メモリキャッシュに加えて、モデルごとのTTL(CACHE_TTL_SEC)付きの
    ディスクキャッシュを持つ。同じプロセス実行内ではメモリキャッシュがヒットし、
    別プロセス(再実行)でもTTL以内であればディスクキャッシュがヒットしてAPI呼び出しを
    省略できる。TTLはモデルの実際の更新頻度に基づく値で、鮮度が問題にならない範囲に
    限定している(詳細はモジュールdocstring参照)。
    """

    def __init__(self, cache_dir: str | Path = _DEFAULT_CACHE_DIR, disk_cache: bool = True):
        self._cache: dict[tuple[str, tuple[float, float], int], dict] = {}
        self.call_count = 0
        self.cache_hit_count = 0
        self.disk_hit_count = 0
        self.failures: list[FailedCell] = []
        self.rate_limited = False
        # 時間の計測(画面表示用。2026-11-12)。API呼び出しした分だけ数える(キャッシュヒットは0秒扱い)。
        self.fetch_sec = 0.0
        self.retry_count = 0
        self.failed_attempt_sec = 0.0
        # 2026-11-13: 間隔の調整・429(1分の上限)の待ちと、受けた429の記録(種類, reason)
        self.pacing_sec = 0.0
        self.minutely_waits = 0
        self.minutely_wait_sec = 0.0
        self.rate_limit_events: list[tuple[str, str]] = []
        # 2026-12-07: キーごとの取得の時刻(UNIX 秒)。API で取った分は取得した時刻、ディスクキャッシュから読んだ分はファイルの更新時刻
        self.fetched_at: dict[tuple, float] = {}
        self._sleep = time.sleep  # テストで差し替える
        self._now = time.time    # テストで差し替える
        self.disk_cache_enabled = disk_cache
        self.cache_dir = Path(cache_dir)
        if self.disk_cache_enabled:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _disk_path(self, key: tuple) -> Path:
        digest = hashlib.sha1(json.dumps(key, ensure_ascii=False).encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read_disk(self, key: tuple, model: str) -> dict | None:
        path = self._disk_path(key)
        if not path.exists():
            return None
        age_sec = time.time() - path.stat().st_mtime
        if age_sec > CACHE_TTL_SEC[model]:
            return None  # 期限切れ。呼び出し元でAPI再取得させる(ファイルは上書きされる)
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return None

    def _write_disk(self, key: tuple, hourly: dict | None) -> None:
        if hourly is None:
            return  # 取得失敗は永続化しない(次回また再試行できるように)
        path = self._disk_path(key)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(hourly, f, ensure_ascii=False)

    def get_hourly(self, lat: float, lon: float, model: str, forecast_days: int, variables: str) -> dict[str, list] | None:
        """指定セルの時系列データを返す。取得に失敗した場合はNone(呼び出し元で欠測として扱う)。"""
        cell = grid_cell(lat, lon, model)
        key = (model, cell, forecast_days, variables)
        if key in self._cache:
            self.cache_hit_count += 1
            return self._cache[key]

        if self.disk_cache_enabled:
            cached = self._read_disk(key, model)
            if cached is not None:
                self._cache[key] = cached
                try:
                    self.fetched_at[key] = self._disk_path(key).stat().st_mtime
                except OSError:
                    pass
                self.disk_hit_count += 1
                self.cache_hit_count += 1
                return cached

        cell_lat, cell_lon = cell
        while True:
            outcome = _fetch_hourly_detailed(cell_lat, cell_lon, model, forecast_days, variables=variables)
            self.call_count += 1
            # 429で中止する場合も数値が残るよう、例外を投げる前に足す
            self.fetch_sec += outcome.elapsed_sec
            self.retry_count += max(outcome.attempts - 1, 0)
            self.failed_attempt_sec += outcome.failed_attempt_sec
            self.pacing_sec += getattr(outcome, "paced_sec", 0.0) or 0.0
            if not (outcome.hourly is None and outcome.rate_limited):
                break
            kind = getattr(outcome, "rate_limit_kind", None) or "unknown"
            rl_reason = getattr(outcome, "rate_limit_reason", None) or ""
            self.rate_limit_events.append((kind, rl_reason))
            if kind == "minutely" and self.minutely_waits < MINUTELY_RETRY_MAX:
                # 1分の上限: 65秒待って同じセルを取り直す(1回の実行で合計5回まで)
                self.minutely_waits += 1
                print(f"    1分の上限のため{MINUTELY_RETRY_WAIT_SEC:.0f}秒待ちます({self.minutely_waits}/{MINUTELY_RETRY_MAX})")
                self._sleep(MINUTELY_RETRY_WAIT_SEC)
                self.minutely_wait_sec += MINUTELY_RETRY_WAIT_SEC
                continue
            self._cache[key] = None
            self.failures.append(FailedCell(model, cell_lat, cell_lon, outcome.reason or "unknown"))
            self.rate_limited = True
            extra = (f"、1分の上限の待ちを{MINUTELY_RETRY_MAX}回使い切りました" if kind == "minutely" else "")
            raise OpenMeteoDailyLimitError(
                f"Open-Meteoが429(利用上限、種類={kind}、reason={rl_reason or '(本文なし)'})を返したため"
                f"{extra}、以降の取得を中止します" + (DAILY_LIMIT_NOTE if kind == "daily" else ""))
        hourly = outcome.hourly
        self._cache[key] = hourly
        if hourly is not None:
            self.fetched_at[key] = self._now()
        if hourly is None:
            self.failures.append(FailedCell(model, cell_lat, cell_lon, outcome.reason or "unknown"))
        if self.disk_cache_enabled:
            self._write_disk(key, hourly)
        return hourly

    def summary(self) -> FetchSummary:
        return FetchSummary(
            total_cells=len(self._cache), api_calls=self.call_count,
            cache_hits=self.cache_hit_count, failed=len(self.failures),
            rate_limited=self.rate_limited,
            fetch_sec=self.fetch_sec, retries=self.retry_count,
            failed_attempt_sec=self.failed_attempt_sec,
            pacing_sec=self.pacing_sec, minutely_waits=self.minutely_waits,
            minutely_wait_sec=self.minutely_wait_sec,
            oldest_fetched_at=self.oldest_fetched_at(),
        )

    def oldest_fetched_at(self) -> float | None:
        """この回に使った予報のうち、いちばん古い取得の時刻(UNIX 秒)。取得に失敗したセルは数えない。無ければ None(2026-12-07)。"""
        vals = [t for k, t in self.fetched_at.items() if self._cache.get(k) is not None]
        return min(vals) if vals else None

    def fetch_failed(self, lat: float, lon: float, model: str, forecast_days: int, variables: str) -> bool:
        """このセルを取りに行って失敗した(メモリに None がある)なら True。通信も、キャッシュヒットの計上もしない。

        「取得はできたが、その時刻は予報の範囲の外」(時系列はある)と「取得に失敗した」を見分けるために使う(2026-11-13)。
        """
        key = (model, grid_cell(lat, lon, model), forecast_days, variables)
        return key in self._cache and self._cache[key] is None
