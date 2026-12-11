"""`generate_report.py --map real` の始まりの予告(地図つきの目安)のテスト。2026-12-10 追加(利用者の決定 2026-12-10)。
通信しない・天文計算をしない。`--map real` を付けないときの予告は変えない(tests/test_wait_notice.py が確かめる)。"""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import generate_report as gr  # noqa: E402
import time_estimates as te  # noqa: E402

SITES = [dict(name="石廊崎", lat=34.602778, lon=138.845278), dict(name="山の地点", lat=36.0, lon=138.0)]
FAKE_STATE = te.CacheState(nights_total=14, nights_ready=14, cells_total=2, cells_fresh=2)


def notice(*args) -> str:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        te.print_start_notice(SimpleNamespace(ASTRO_CACHE_DIR=None), "report", *args)
    return err.getvalue()


class MapStartNotice(unittest.TestCase):
    def test_map_real_uses_the_map_row(self):
        # 地点の保存がそろっていても足りなくても、地図つきの実測(予報の保存が無いとき)を出す。保存の見積もりは読まない
        with mock.patch.object(te, "cache_state", side_effect=AssertionError("見積もりを読んだ")):
            got = notice("stars", lambda: list(SITES), "ecmwf", "real")
        e = te.BY_KEY["report/stars/map"]
        self.assertEqual(got, f"2 地点の星空の条件を調べてレポートを作ります(時間の目安: {e.text}({te.MAP_NOTE}))\n")
        self.assertEqual(got, "2 地点の星空の条件を調べてレポートを作ります"
                              "(時間の目安: 約9分(予報の保存が無いとき。保存が残っていれば短くなります))\n")
        # 2026-12-12: 約6分 → 約9分(星空レーダーが全部の夜を描く形にして測り直した。time_estimates.py の report/stars/map)

    def test_schema_and_default_are_unchanged(self):
        with mock.patch.object(te, "cache_state", lambda *a, **k: te.CacheState(**vars(FAKE_STATE))):
            default = notice("stars", lambda: list(SITES), "ecmwf")
            schema = notice("stars", lambda: list(SITES), "ecmwf", "schema")
        self.assertEqual(default, schema)
        self.assertEqual(default, "2 地点の星空の条件を調べてレポートを作ります(時間の目安: 約21秒)\n")

    def test_no_map_row_keeps_the_old_notice(self):
        # 天の川モードには地図つきの実測の行が無い → 今までの予告のまま(新しい数字を作らない)
        self.assertIsNone(te.map_time_text("report", "milkyway"))
        with mock.patch.object(te, "cache_state", lambda *a, **k: te.CacheState(**vars(FAKE_STATE))):
            self.assertEqual(notice("milkyway", lambda: list(SITES), "ecmwf", "real"),
                             notice("milkyway", lambda: list(SITES), "ecmwf"))

    def test_failure_does_not_stop(self):
        def broken():
            raise RuntimeError("壊れた一覧")
        self.assertEqual(notice("stars", broken, "ecmwf", "real"), f"レポートの生成を始めます(時間の目安: {te.UNMEASURED_PHRASE})\n")


class GenerateReportPassesMapMode(unittest.TestCase):
    def run_main(self, argv):
        seen = []
        with mock.patch.object(te, "print_start_notice", lambda *a: seen.append(a)), \
                mock.patch.object(gr, "GridCloudCache", lambda: mock.MagicMock()), \
                mock.patch.object(gr, "timing_line", lambda *a: "内訳"), \
                mock.patch.object(gr, "make_astro_cache", lambda mode: None), \
                mock.patch.object(gr, "_generate", lambda *a, **k: 0):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(gr.main(argv), 0)
        self.assertEqual(len(seen), 1)
        return seen[0]

    def test_map_mode_is_passed_by_position(self):
        self.assertEqual(self.run_main(["--target", "stars", "--map", "real"])[5], "real")
        self.assertEqual(self.run_main(["--target", "stars"])[5], "schema")


if __name__ == "__main__":
    unittest.main()
