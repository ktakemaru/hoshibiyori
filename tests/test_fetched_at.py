"""出力の取得の時刻(2026-12-07。grid_cache.GridCloudCache.oldest_fetched_at と explore_json の fetch.oldest_fetched_at)。
ネットワークは使わない(_fetch_hourly_detailed をモックする)。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "step5_cloud_forecast"))
sys.path.insert(0, str(ROOT))

import cloud_forecast  # noqa: E402
import explore_json as ej  # noqa: E402
from grid_cache import GridCloudCache  # noqa: E402

OK = {"time": ["2026-12-07T00:00"], "cloudcover": [10]}


class OldestFetchedAt(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def fetch(self, *outcomes):
        return mock.patch("grid_cache._fetch_hourly_detailed", side_effect=list(outcomes))

    def test_api_fetches_use_the_time_of_fetching(self):
        c = GridCloudCache(cache_dir=self._tmp.name)
        times = iter([1_000_000.0, 1_000_500.0])
        c._now = lambda: next(times)
        with self.fetch(cloud_forecast.FetchOutcome(OK), cloud_forecast.FetchOutcome(OK)):
            c.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")
            c.get_hourly(36.0, 139.0, "jma_msm", 4, "cloudcover")
            c.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")      # 同じセル(メモリ): 時刻は変わらない
        self.assertEqual(c.summary().oldest_fetched_at, 1_000_000.0)

    def test_disk_hits_use_the_file_time(self):
        first = GridCloudCache(cache_dir=self._tmp.name)
        with self.fetch(cloud_forecast.FetchOutcome(OK)):
            first.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")
        f = next(Path(self._tmp.name).glob("*.json"))
        import time
        old = time.time() - 600
        os.utime(f, (old, old))
        second = GridCloudCache(cache_dir=self._tmp.name)
        second.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")
        self.assertEqual(second.summary().api_calls, 0)
        self.assertAlmostEqual(second.summary().oldest_fetched_at, old, places=3)

    def test_failures_are_not_counted_and_none_when_nothing_used(self):
        c = GridCloudCache(cache_dir=self._tmp.name)
        with self.fetch(cloud_forecast.FetchOutcome(None, reason="ConnectionError: x")):
            c.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")
        self.assertIsNone(c.summary().oldest_fetched_at)

    def test_output_field(self):
        c = GridCloudCache(cache_dir=self._tmp.name)
        c._now = lambda: 1_796_600_000.0
        with self.fetch(cloud_forecast.FetchOutcome(OK)):
            c.get_hourly(35.0, 139.0, "jma_msm", 4, "cloudcover")
        rec = ej.fetch_record(c.summary(), c.failures)
        self.assertEqual(rec["oldest_fetched_at"], ej.fetched_at_iso(1_796_600_000.0))
        self.assertTrue(rec["oldest_fetched_at"].endswith("+09:00"))
        self.assertIsNone(ej.fetch_record(GridCloudCache(cache_dir=self._tmp.name).summary(), [])["oldest_fetched_at"])


if __name__ == "__main__":
    unittest.main()
