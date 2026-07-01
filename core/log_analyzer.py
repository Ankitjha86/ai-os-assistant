"""
log_analyzer.py
----------------
Reads recent system/application log entries and explains them in plain
language.

Two modes:
  1. AI mode (if ANTHROPIC_API_KEY is set): sends a batch of log lines to
     Claude for a natural-language explanation + suggested fix.
  2. Rule-based fallback (always available, no internet needed): pattern
     matches common Windows error codes / exception types against a
     lookup table of plain-English explanations.

On Windows, real log entries come from the Event Log via pywin32
(win32evtlog). This module is written so it can also read a plain .log/.txt
file for testing on non-Windows machines.
"""

from dataclasses import dataclass
from typing import List, Optional
import os
import re

from utils.config import (
    USE_AI_LOG_EXPLANATIONS,
    ANTHROPIC_MODEL,
    WINDOWS_SYSTEM_LOG_SOURCES,
)

try:
    import win32evtlog  # pywin32, Windows-only
    _HAS_WIN32 = True
except ImportError:
    _HAS_WIN32 = False


@dataclass
class LogEntry:
    source: str
    level: str          # "Error" | "Warning" | "Information"
    event_id: int
    message: str
    timestamp: Optional[str] = None


@dataclass
class LogExplanation:
    entry: LogEntry
    plain_language: str
    likely_cause: str
    suggested_fix: str
    engine: str  # "ai" | "rule-based"


# --- Rule-based fallback knowledge base --------------------------------
# Maps a regex matched against the raw message to a canned explanation.
# This is deliberately small/curated; extend as needed.
_RULE_PATTERNS = [
    (
        re.compile(r"0xC0000005|access violation", re.I),
        "The application tried to read or write memory it wasn't allowed to access.",
        "Usually caused by a bug in the app (e.g. a null/dangling pointer) or a corrupted DLL.",
        "Update or reinstall the app; if it persists, check for a driver update related to the affected component.",
    ),
    (
        re.compile(r"disk.*full|not enough space|0x80070070", re.I),
        "The system or an application ran out of disk space to write data.",
        "The drive hosting Windows or the app's data is nearly full.",
        "Free up space (Disk Cleanup, uninstall unused apps) or move data to another drive.",
    ),
    (
        re.compile(r"service.*fail(ed)? to start|0x8007042c", re.I),
        "A Windows service failed to start correctly.",
        "This can happen after an update, a misconfigured dependency, or a permissions issue.",
        "Open services.msc, check the service's dependencies, and try starting it manually to see the detailed error.",
    ),
    (
        re.compile(r"out of memory|insufficient memory|0xE0000008", re.I),
        "An application ran out of available memory to complete an operation.",
        "Too many programs open at once, or a memory leak in one specific app.",
        "Close unused applications, check the Processes tab for a leaking process, or add more RAM if this is frequent.",
    ),
    (
        re.compile(r"driver.*(crash|fail|not responding)", re.I),
        "A hardware driver crashed or stopped responding.",
        "Outdated, corrupted, or incompatible driver — often graphics, network, or audio drivers.",
        "Update the driver from the manufacturer's site, or roll back a recent driver update via Device Manager.",
    ),
    (
        re.compile(r"application error|stopped working|has stopped", re.I),
        "An application crashed unexpectedly and Windows closed it.",
        "Could be a software bug, corrupted install, or a conflict with another program.",
        "Restart the app; if it recurs, check for updates or repair/reinstall it.",
    ),
]

_DEFAULT_EXPLANATION = (
    "This looks like a system or application event that doesn't match a common known pattern.",
    "Could be app-specific behavior — check the source application name and event ID for more context.",
    "Search the exact Event ID + source name online, or enable AI-powered analysis for a more specific explanation.",
)


def explain_rule_based(entry: LogEntry) -> LogExplanation:
    for pattern, plain, cause, fix in _RULE_PATTERNS:
        if pattern.search(entry.message):
            return LogExplanation(entry, plain, cause, fix, engine="rule-based")

    plain, cause, fix = _DEFAULT_EXPLANATION
    return LogExplanation(entry, plain, cause, fix, engine="rule-based")


def explain_with_ai(entry: LogEntry) -> Optional[LogExplanation]:
    """
    Calls the Anthropic API for a richer explanation. Requires
    ANTHROPIC_API_KEY to be set in the environment. Falls back to None
    on any error so the caller can use the rule-based explainer instead.
    """
    if not USE_AI_LOG_EXPLANATIONS:
        return None
    try:
        import anthropic
        client = anthropic.Anthropic()
        prompt = (
            "You are helping a non-technical Windows user understand a system log entry. "
            "In 3 short lines, give: (1) Plain-language explanation, (2) Likely cause, "
            "(3) A suggested fix. Be concise and avoid jargon.\n\n"
            f"Source: {entry.source}\nLevel: {entry.level}\nEvent ID: {entry.event_id}\n"
            f"Message: {entry.message}"
        )
        response = client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
        lines = [l.strip("- ").strip() for l in text.splitlines() if l.strip()]
        plain = lines[0] if len(lines) > 0 else "See details below."
        cause = lines[1] if len(lines) > 1 else ""
        fix = lines[2] if len(lines) > 2 else ""
        return LogExplanation(entry, plain, cause, fix, engine="ai")
    except Exception:
        return None


def explain(entry: LogEntry) -> LogExplanation:
    """Public entry point: try AI first (if enabled), fall back to rules."""
    if USE_AI_LOG_EXPLANATIONS:
        ai_result = explain_with_ai(entry)
        if ai_result:
            return ai_result
    return explain_rule_based(entry)


# --- Log reading ---------------------------------------------------------

def read_windows_event_log(source: str = "Application", max_entries: int = 25) -> List[LogEntry]:
    """Read recent entries from a Windows Event Log channel (Application/System)."""
    if not _HAS_WIN32:
        return []

    entries = []
    flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
    handle = win32evtlog.OpenEventLog(None, source)
    try:
        while len(entries) < max_entries:
            records = win32evtlog.ReadEventLog(handle, flags, 0)
            if not records:
                break
            for rec in records:
                if len(entries) >= max_entries:
                    break
                level_map = {1: "Error", 2: "Warning", 4: "Information"}
                level = level_map.get(rec.EventType, "Information")
                if level not in ("Error", "Warning"):
                    continue  # skip noisy info-level events by default
                message = " ".join(rec.StringInserts) if rec.StringInserts else str(rec.SourceName)
                entries.append(LogEntry(
                    source=rec.SourceName,
                    level=level,
                    event_id=rec.EventID & 0xFFFF,
                    message=message,
                    timestamp=str(rec.TimeGenerated),
                ))
    finally:
        win32evtlog.CloseEventLog(handle)
    return entries


def read_text_log_file(path: str, max_entries: int = 25) -> List[LogEntry]:
    """Fallback reader for a plain-text log file (useful for non-Windows dev/testing)."""
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, "r", errors="ignore") as f:
        lines = f.readlines()[-max_entries:]
    for line in lines:
        level = "Error" if re.search(r"error", line, re.I) else (
            "Warning" if re.search(r"warn", line, re.I) else "Information"
        )
        entries.append(LogEntry(source="app.log", level=level, event_id=0, message=line.strip()))
    return entries


def get_recent_entries(max_entries: int = 25) -> List[LogEntry]:
    """Best-effort: read from Windows Event Log if available, else app's own log file."""
    if _HAS_WIN32:
        all_entries = []
        for source in WINDOWS_SYSTEM_LOG_SOURCES:
            all_entries.extend(read_windows_event_log(source, max_entries))
        return all_entries[:max_entries]

    from utils.config import APP_LOG_FILE
    return read_text_log_file(APP_LOG_FILE, max_entries)
