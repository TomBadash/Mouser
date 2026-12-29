import ctypes
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

from core import memory_monitor


class FormatMemoryLineTests(unittest.TestCase):
    def test_includes_footprint_rss_and_python_heap(self):
        line = memory_monitor.format_memory_line(
            {"footprint": 100 * 1024 * 1024, "rss": 50 * 1024 * 1024}, uptime=12.7
        )
        self.assertTrue(line.startswith("[Memory] "))
        self.assertIn("footprint=100.0MB", line)
        self.assertIn("rss=50.0MB", line)
        self.assertIn("py_heap_blocks=", line)
        self.assertIn("threads=", line)
        self.assertIn("uptime=12s", line)

    def test_missing_sample_still_produces_a_line(self):
        line = memory_monitor.format_memory_line({}, uptime=0)
        self.assertIn("footprint=unavailable", line)
        self.assertIn("uptime=0s", line)


class SampleProcessMemoryTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux /proc sampler")
    def test_linux_sampler_reports_positive_rss(self):
        stats = memory_monitor.sample_process_memory()
        self.assertGreater(stats["rss"], 0)
        self.assertEqual(stats["footprint"], stats["rss"])

    def test_sampler_failure_returns_empty_dict(self):
        with patch.object(memory_monitor, "_sample_linux", side_effect=OSError), \
                patch.object(memory_monitor, "_sample_macos", side_effect=OSError), \
                patch.object(memory_monitor, "_sample_windows", side_effect=OSError):
            self.assertEqual(memory_monitor.sample_process_memory(), {})

    def test_windows_sampler_builds_its_ctypes_types_once(self):
        # ctypes never frees a type passed to POINTER(); one per sample leaked.
        memory_monitor._windows_api.cache_clear()
        self.addCleanup(memory_monitor._windows_api.cache_clear)
        with patch.object(ctypes, "WinDLL", MagicMock(), create=True):
            first = memory_monitor._windows_api()
            memory_monitor._sample_windows()
            memory_monitor._sample_windows()
            self.assertEqual(ctypes.WinDLL.call_count, 2)  # kernel32 + psapi
            self.assertIs(memory_monitor._windows_api()[0], first[0])


class MemoryMonitorTests(unittest.TestCase):
    def test_logs_immediately_then_periodically_and_stops(self):
        lines = []
        monitor = memory_monitor.MemoryMonitor(1.0, log=lines.append)
        monitor._interval = 0.05  # bypass the 1 s floor for a fast test
        monitor.start()
        try:
            deadline = time.time() + 2
            while len(lines) < 3 and time.time() < deadline:
                time.sleep(0.01)
        finally:
            monitor.stop()
        self.assertGreaterEqual(len(lines), 3)
        self.assertTrue(all(line.startswith("[Memory] ") for line in lines))
        count = len(lines)
        time.sleep(0.15)
        self.assertEqual(len(lines), count)

    def test_logging_failure_does_not_kill_the_thread(self):
        def boom(_line):
            raise RuntimeError("log failed")

        monitor = memory_monitor.MemoryMonitor(1.0, log=boom)
        monitor.log_once()  # must not raise


if __name__ == "__main__":
    unittest.main()
