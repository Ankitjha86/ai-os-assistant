"""
crash_predictor.py
-------------------
Heuristic-based analysis of process history to:
  1. Detect likely memory leaks (sustained upward memory trend)
  2. Score "crash risk" for each process based on resource pressure

No ML training required. This uses simple linear-trend + threshold heuristics,
which are transparent, explainable, and cheap to run every poll cycle.
For a v2, the growth-rate history collected here could feed a small
regression/anomaly model instead of a fixed threshold.
"""

from dataclasses import dataclass
from typing import List, Optional
import statistics

from core.process_monitor import ProcessSample
from utils.config import (
    MEMORY_LEAK_GROWTH_THRESHOLD_MB,
    MEMORY_LEAK_MIN_SAMPLES,
    CRASH_RISK_CPU_THRESHOLD,
    CRASH_RISK_MEM_THRESHOLD_PCT,
    CRASH_RISK_HANDLE_THRESHOLD,
)


@dataclass
class LeakVerdict:
    pid: int
    name: str
    is_leaking: bool
    growth_rate_mb_per_sample: float
    current_memory_mb: float
    confidence: str  # "low" | "medium" | "high"


@dataclass
class CrashRisk:
    pid: int
    name: str
    risk_score: int          # 0-100
    risk_level: str          # "low" | "medium" | "high" | "critical"
    reasons: List[str]


def _linear_trend(values: List[float]) -> float:
    """
    Very small least-squares slope estimator (avoids pulling in numpy/scipy
    just for this). Returns average change per sample index.
    """
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2
    y_mean = sum(values) / n
    numerator = sum((i - x_mean) * (v - y_mean) for i, v in enumerate(values))
    denominator = sum((i - x_mean) ** 2 for i in range(n))
    if denominator == 0:
        return 0.0
    return numerator / denominator


def detect_memory_leak(history: List[ProcessSample]) -> Optional[LeakVerdict]:
    """Analyze a single process's sample history for a leak pattern."""
    if len(history) < MEMORY_LEAK_MIN_SAMPLES:
        return None

    mem_values = [s.memory_mb for s in history]
    slope = _linear_trend(mem_values)  # MB growth per sample

    is_leaking = slope >= MEMORY_LEAK_GROWTH_THRESHOLD_MB

    # Confidence based on how consistent the growth is (low variance in deltas = high confidence)
    deltas = [mem_values[i + 1] - mem_values[i] for i in range(len(mem_values) - 1)]
    positive_ratio = sum(1 for d in deltas if d > 0) / len(deltas) if deltas else 0

    if positive_ratio > 0.85 and is_leaking:
        confidence = "high"
    elif positive_ratio > 0.6 and is_leaking:
        confidence = "medium"
    else:
        confidence = "low"
        is_leaking = is_leaking and positive_ratio > 0.5

    last = history[-1]
    return LeakVerdict(
        pid=last.pid,
        name=last.name,
        is_leaking=is_leaking,
        growth_rate_mb_per_sample=round(slope, 2),
        current_memory_mb=round(last.memory_mb, 1),
        confidence=confidence,
    )


def assess_crash_risk(history: List[ProcessSample]) -> Optional[CrashRisk]:
    """
    Score how likely a process is to crash / hang / cause instability soon,
    based on current + recent resource pressure signals.
    """
    if not history:
        return None

    latest = history[-1]
    reasons = []
    score = 0

    # Sustained high CPU
    recent = history[-5:]
    avg_cpu = statistics.mean(s.cpu_percent for s in recent)
    if avg_cpu >= CRASH_RISK_CPU_THRESHOLD:
        score += 35
        reasons.append(f"Sustained CPU usage at {avg_cpu:.0f}% over last {len(recent)} samples")

    # High memory share of total system RAM
    if latest.memory_percent >= CRASH_RISK_MEM_THRESHOLD_PCT:
        score += 35
        reasons.append(f"Using {latest.memory_percent:.1f}% of system memory")

    # Excessive handles (Windows resource exhaustion signal)
    if latest.num_handles and latest.num_handles >= CRASH_RISK_HANDLE_THRESHOLD:
        score += 20
        reasons.append(f"{latest.num_handles} open handles (possible handle leak)")

    # Active memory leak adds risk
    leak = detect_memory_leak(history)
    if leak and leak.is_leaking and leak.confidence in ("medium", "high"):
        score += 25
        reasons.append(
            f"Memory growing ~{leak.growth_rate_mb_per_sample:.1f} MB/sample "
            f"({leak.confidence} confidence leak)"
        )

    # Not-responding status is a strong direct signal
    if latest.status.lower() in ("not_responding", "zombie"):
        score += 40
        reasons.append(f"Process status reported as '{latest.status}'")

    score = min(score, 100)

    if score >= 75:
        level = "critical"
    elif score >= 50:
        level = "high"
    elif score >= 25:
        level = "medium"
    else:
        level = "low"

    if not reasons:
        reasons.append("No significant risk signals detected")

    return CrashRisk(
        pid=latest.pid,
        name=latest.name,
        risk_score=score,
        risk_level=level,
        reasons=reasons,
    )


def rank_top_risks(all_histories: dict, top_n: int = 5) -> List[CrashRisk]:
    """Given {pid: [ProcessSample,...]}, return the top_n riskiest processes."""
    risks = []
    for pid, hist in all_histories.items():
        r = assess_crash_risk(hist)
        if r:
            risks.append(r)
    risks.sort(key=lambda r: r.risk_score, reverse=True)
    return risks[:top_n]
