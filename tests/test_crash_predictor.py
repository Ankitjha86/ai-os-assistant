"""
Headless tests for core/crash_predictor.py using synthetic ProcessSample data
(no psutil / live processes / GUI required). Run with:

    python -m pytest tests/ -v

or just:

    python tests/test_crash_predictor.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.process_monitor import ProcessSample
from core.crash_predictor import detect_memory_leak, assess_crash_risk


def make_samples(pid, name, mem_values, cpu_values=None, status="running", handles=100):
    cpu_values = cpu_values or [10.0] * len(mem_values)
    return [
        ProcessSample(
            pid=pid, name=name, cpu_percent=cpu, memory_mb=mem,
            memory_percent=(mem / 8000) * 100, num_threads=10,
            num_handles=handles, status=status,
        )
        for mem, cpu in zip(mem_values, cpu_values)
    ]


def test_detects_clear_memory_leak():
    # Steady, near-monotonic growth of ~10MB per sample
    mem_values = [100 + i * 10 for i in range(20)]
    samples = make_samples(1234, "leaky.exe", mem_values)
    verdict = detect_memory_leak(samples)
    assert verdict is not None
    assert verdict.is_leaking is True
    assert verdict.confidence in ("high", "medium")
    print("PASS: test_detects_clear_memory_leak")


def test_stable_memory_not_flagged():
    # Flat memory with small noise should NOT be flagged as leaking
    import random
    random.seed(42)
    mem_values = [500 + random.uniform(-2, 2) for _ in range(20)]
    samples = make_samples(5678, "stable.exe", mem_values)
    verdict = detect_memory_leak(samples)
    assert verdict is not None
    assert verdict.is_leaking is False
    print("PASS: test_stable_memory_not_flagged")


def test_insufficient_history_returns_none():
    samples = make_samples(999, "new.exe", [100, 105, 110])  # below MEM_LEAK_MIN_SAMPLES
    verdict = detect_memory_leak(samples)
    assert verdict is None
    print("PASS: test_insufficient_history_returns_none")


def test_high_cpu_flags_crash_risk():
    samples = make_samples(42, "hungry.exe", [200] * 10, cpu_values=[95.0] * 10)
    risk = assess_crash_risk(samples)
    assert risk is not None
    assert risk.risk_level in ("medium", "high", "critical")
    assert any("CPU" in r for r in risk.reasons)
    print("PASS: test_high_cpu_flags_crash_risk")


def test_not_responding_status_flags_risk():
    samples = make_samples(7, "frozen.exe", [300] * 5, status="not_responding")
    risk = assess_crash_risk(samples)
    assert risk is not None
    assert risk.risk_score >= 40
    print("PASS: test_not_responding_status_flags_risk")


def test_low_risk_process():
    samples = make_samples(1, "idle.exe", [50] * 10, cpu_values=[1.0] * 10)
    risk = assess_crash_risk(samples)
    assert risk is not None
    assert risk.risk_level == "low"
    print("PASS: test_low_risk_process")


if __name__ == "__main__":
    test_detects_clear_memory_leak()
    test_stable_memory_not_flagged()
    test_insufficient_history_returns_none()
    test_high_cpu_flags_crash_risk()
    test_not_responding_status_flags_risk()
    test_low_risk_process()
    print("\nAll tests passed.")
