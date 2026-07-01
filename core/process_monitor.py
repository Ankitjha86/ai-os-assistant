"""
process_monitor.py
-------------------
Polls running processes at a fixed interval and keeps a rolling history of
CPU / memory usage per process. Emits Qt signals so the GUI can update live.

This module has no GUI dependencies other than QThread/pyqtSignal, so the
sampling logic itself (ProcessSampler) can be unit-tested headlessly.
"""

from collections import deque, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Deque, List

import time
import psutil

from utils.config import PROCESS_POLL_INTERVAL_SEC, HISTORY_WINDOW_SIZE

try:
    from PyQt5.QtCore import QThread, pyqtSignal
    _HAS_QT = True
except ImportError:  # allows headless testing without PyQt installed
    _HAS_QT = False
    class QThread:  # minimal stub
        def __init__(self, *a, **kw): pass
    def pyqtSignal(*a, **kw):
        return None


@dataclass
class ProcessSample:
    pid: int
    name: str
    cpu_percent: float
    memory_mb: float
    memory_percent: float
    num_threads: int
    num_handles: int
    status: str
    timestamp: float = field(default_factory=time.time)


class ProcessSampler:
    """
    Pure-Python sampling logic (no Qt). Keeps a rolling window of samples
    per PID so trend-based analysis (e.g. memory leak detection) is possible.
    """

    def __init__(self, history_size: int = HISTORY_WINDOW_SIZE):
        self.history_size = history_size
        self.history: Dict[int, Deque[ProcessSample]] = defaultdict(
            lambda: deque(maxlen=self.history_size)
        )
        # Warm up psutil's internal cpu_percent baseline
        for p in psutil.process_iter():
            try:
                p.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    def sample(self) -> List[ProcessSample]:
        """Take one snapshot of all running processes."""
        samples = []
        for p in psutil.process_iter(
            ["pid", "name", "status", "num_threads"]
        ):
            try:
                with p.oneshot():
                    mem_info = p.memory_info()
                    mem_mb = mem_info.rss / (1024 * 1024)
                    mem_pct = p.memory_percent()
                    cpu_pct = p.cpu_percent(None)
                    num_threads = p.num_threads()
                    try:
                        num_handles = p.num_handles()  # Windows-only
                    except AttributeError:
                        num_handles = 0
                    status = p.status()

                sample = ProcessSample(
                    pid=p.pid,
                    name=p.info.get("name") or "unknown",
                    cpu_percent=cpu_pct,
                    memory_mb=mem_mb,
                    memory_percent=mem_pct,
                    num_threads=num_threads,
                    num_handles=num_handles,
                    status=status,
                )
                samples.append(sample)
                self.history[p.pid].append(sample)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        self._prune_dead_pids(samples)
        return samples

    def _prune_dead_pids(self, latest_samples: List[ProcessSample]):
        alive_pids = {s.pid for s in latest_samples}
        dead = [pid for pid in self.history if pid not in alive_pids]
        for pid in dead:
            del self.history[pid]

    def get_history(self, pid: int) -> List[ProcessSample]:
        return list(self.history.get(pid, []))

    def system_snapshot(self) -> dict:
        """System-wide resource usage, used for the dashboard + optimizer."""
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage("C:\\" if psutil.WINDOWS else "/")
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": vm.percent,
            "memory_used_gb": vm.used / (1024 ** 3),
            "memory_total_gb": vm.total / (1024 ** 3),
            "disk_percent": disk.percent,
            "boot_time": psutil.boot_time(),
        }


if _HAS_QT:
    class ProcessMonitorThread(QThread):
        """Background QThread wrapper that emits samples on a timer."""

        samples_ready = pyqtSignal(list)        # List[ProcessSample]
        system_ready = pyqtSignal(dict)          # system_snapshot dict

        def __init__(self, interval: float = PROCESS_POLL_INTERVAL_SEC, parent=None):
            super().__init__(parent)
            self.interval = interval
            self.sampler = ProcessSampler()
            self._running = False

        def run(self):
            self._running = True
            while self._running:
                samples = self.sampler.sample()
                self.samples_ready.emit(samples)
                self.system_ready.emit(self.sampler.system_snapshot())
                time.sleep(self.interval)

        def stop(self):
            self._running = False
            self.wait(2000)
