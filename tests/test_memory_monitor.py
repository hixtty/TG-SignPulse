"""backend.utils.memory_monitor.MemoryMonitor 单元测试"""

from __future__ import annotations

import pytest

from backend.utils import memory_monitor as memory_monitor_module
from backend.utils.memory_monitor import MemoryMonitor, release_process_memory


def test_snapshot_and_stats():
    monitor = MemoryMonitor(threshold_mb=10_000, max_history=10)
    snap = monitor.snapshot()
    assert snap.rss_bytes > 0
    assert snap.rss_mb > 0
    stats = monitor.get_stats()
    assert stats["snapshot_count"] == 1
    assert stats["threshold_mb"] == 10_000
    assert "current_rss_mb" in stats


def test_check_below_threshold_returns_none():
    monitor = MemoryMonitor(threshold_mb=10_000)
    assert monitor.check() is None
    assert monitor.alerts == []


def test_check_above_threshold_alerts_and_gc():
    alerts = []
    monitor = MemoryMonitor(
        threshold_mb=0.000001,  # 几乎必然超限
        gc_enabled=True,
        alert_callback=alerts.append,
        max_history=5,
    )
    alert = monitor.check()
    assert alert is not None
    assert alert.rss_mb >= alert.threshold_mb
    assert len(monitor.alerts) == 1
    assert len(alerts) == 1
    assert len(monitor.gc_records) >= 1


def test_force_gc_and_clear_history():
    monitor = MemoryMonitor(threshold_mb=10_000, max_history=3)
    monitor.snapshot()
    record = monitor.force_gc()
    assert record.collected_objects >= 0
    assert isinstance(record.allocator_trimmed, bool)
    assert len(monitor.gc_records) == 1
    monitor.clear_history()
    assert monitor.snapshots == []
    assert monitor.alerts == []
    assert monitor.gc_records == []


def test_invalid_max_history():
    with pytest.raises(ValueError):
        MemoryMonitor(max_history=0)


def test_release_process_memory_skips_below_threshold(monkeypatch):
    class FakeProcess:
        def memory_info(self):
            return type("MemoryInfo", (), {"rss": 10 * 1024 * 1024})()

    collect_called = False

    def fake_collect():
        nonlocal collect_called
        collect_called = True
        return 0

    monkeypatch.setattr(memory_monitor_module.gc, "collect", fake_collect)
    assert release_process_memory(min_rss_mb=20, process=FakeProcess()) is None
    assert collect_called is False


def test_release_process_memory_collects_and_trims(monkeypatch):
    class FakeProcess:
        def __init__(self):
            self._rss_values = iter((200, 150))

        def memory_info(self):
            rss_mb = next(self._rss_values)
            return type("MemoryInfo", (), {"rss": rss_mb * 1024 * 1024})()

    monkeypatch.setattr(memory_monitor_module.gc, "collect", lambda: 7)
    monkeypatch.setattr(memory_monitor_module, "_malloc_trim", lambda: True)

    record = release_process_memory(min_rss_mb=100, process=FakeProcess())
    assert record is not None
    assert record.collected_objects == 7
    assert record.allocator_trimmed is True
    assert record.rss_before_mb == 200
    assert record.rss_after_mb == 150
    assert record.freed_mb == 50
