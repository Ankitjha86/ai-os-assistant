"""
optimizer.py
------------
Generates plain-language, actionable optimization suggestions based on:
  - system-wide resource pressure (CPU / RAM / disk)
  - per-process crash risk / leak findings
  - simple "known heavy process" heuristics

This is intentionally rule-based (transparent + fast) rather than ML-based.
"""

from dataclasses import dataclass
from typing import List

from core.crash_predictor import CrashRisk, LeakVerdict
from utils.config import (
    SYSTEM_MEM_WARNING_PCT,
    SYSTEM_CPU_WARNING_PCT,
    SYSTEM_DISK_WARNING_PCT,
)

# Processes commonly safe to suggest closing/restarting when misbehaving.
# (Never auto-kill anything — suggestions only, user always confirms.)
KNOWN_RESOURCE_HEAVY = {
    "chrome.exe": "Browser tabs often accumulate memory over long sessions — consider closing unused tabs or restarting Chrome.",
    "msedge.exe": "Edge tabs can accumulate memory over long sessions — consider restarting the browser.",
    "teams.exe": "Microsoft Teams is known for high idle memory usage — restarting it periodically can help.",
    "slack.exe": "Slack's Electron process can grow over multi-day uptime — a restart usually frees memory quickly.",
    "explorer.exe": "If Explorer is using high CPU, a large folder preview or thumbnail cache rebuild may be running.",
}


@dataclass
class Suggestion:
    severity: str   # "info" | "warning" | "critical"
    title: str
    detail: str


def system_suggestions(snapshot: dict) -> List[Suggestion]:
    suggestions = []

    if snapshot["memory_percent"] >= SYSTEM_MEM_WARNING_PCT:
        suggestions.append(Suggestion(
            severity="warning" if snapshot["memory_percent"] < 95 else "critical",
            title="System memory is under pressure",
            detail=(
                f"{snapshot['memory_percent']:.0f}% of RAM in use "
                f"({snapshot['memory_used_gb']:.1f} GB / {snapshot['memory_total_gb']:.1f} GB). "
                "Consider closing unused applications, or check the Processes tab for the top consumers."
            ),
        ))

    if snapshot["cpu_percent"] >= SYSTEM_CPU_WARNING_PCT:
        suggestions.append(Suggestion(
            severity="warning",
            title="High overall CPU usage",
            detail=(
                f"CPU usage is at {snapshot['cpu_percent']:.0f}%. If this is sustained, "
                "check for background updates, indexing, or a runaway process in the Processes tab."
            ),
        ))

    if snapshot["disk_percent"] >= SYSTEM_DISK_WARNING_PCT:
        suggestions.append(Suggestion(
            severity="warning",
            title="Disk space running low",
            detail=(
                f"System drive is {snapshot['disk_percent']:.0f}% full. Low disk space can slow "
                "virtual memory paging and increase crash risk under memory pressure."
            ),
        ))

    return suggestions


def process_suggestions(risks: List[CrashRisk], leaks: List[LeakVerdict]) -> List[Suggestion]:
    suggestions = []

    for r in risks:
        if r.risk_level in ("high", "critical"):
            hint = KNOWN_RESOURCE_HEAVY.get(r.name.lower(), "")
            detail = "; ".join(r.reasons)
            if hint:
                detail += f" — {hint}"
            suggestions.append(Suggestion(
                severity="critical" if r.risk_level == "critical" else "warning",
                title=f"{r.name} (PID {r.pid}) shows {r.risk_level} crash risk",
                detail=detail,
            ))

    for leak in leaks:
        if leak.is_leaking and leak.confidence in ("medium", "high"):
            hint = KNOWN_RESOURCE_HEAVY.get(leak.name.lower(), "")
            detail = (
                f"Memory has grown steadily to {leak.current_memory_mb:.0f} MB "
                f"(~{leak.growth_rate_mb_per_sample:.1f} MB per sample, {leak.confidence} confidence)."
            )
            if hint:
                detail += f" {hint}"
            suggestions.append(Suggestion(
                severity="warning",
                title=f"Possible memory leak in {leak.name} (PID {leak.pid})",
                detail=detail,
            ))

    return suggestions


def all_suggestions(snapshot: dict, risks: List[CrashRisk], leaks: List[LeakVerdict]) -> List[Suggestion]:
    combined = system_suggestions(snapshot) + process_suggestions(risks, leaks)
    order = {"critical": 0, "warning": 1, "info": 2}
    combined.sort(key=lambda s: order.get(s.severity, 3))
    return combined
