"""
Central configuration for the AI Operating System Assistant.
Edit these values to tune monitoring sensitivity, refresh rates, and paths.
"""

import os

# --- App metadata ---
APP_NAME = "AI OS Assistant"
APP_VERSION = "0.1.0"

# --- Paths ---
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(BASE_DIR, "logs")
APP_LOG_FILE = os.path.join(LOG_DIR, "app_assistant.log")
WINDOWS_SYSTEM_LOG_SOURCES = ["Application", "System"]  # Windows Event Log channels

os.makedirs(LOG_DIR, exist_ok=True)

# --- Monitoring settings ---
PROCESS_POLL_INTERVAL_SEC = 2.0          # how often we sample processes
HISTORY_WINDOW_SIZE = 30                 # number of samples kept per process for trend analysis
MEMORY_LEAK_GROWTH_THRESHOLD_MB = 5.0    # avg MB growth per sample considered "leaking"
MEMORY_LEAK_MIN_SAMPLES = 10             # minimum samples before flagging a leak
CRASH_RISK_CPU_THRESHOLD = 90.0          # sustained CPU % considered risky
CRASH_RISK_MEM_THRESHOLD_PCT = 85.0      # % of system memory used by one process considered risky
CRASH_RISK_HANDLE_THRESHOLD = 8000       # excessive open handles (Windows) -> risk signal

# --- System-wide thresholds (optimization suggestions) ---
SYSTEM_MEM_WARNING_PCT = 80.0
SYSTEM_CPU_WARNING_PCT = 85.0
SYSTEM_DISK_WARNING_PCT = 90.0

# --- Voice control ---
WAKE_WORD = "assistant"
VOICE_LISTEN_TIMEOUT_SEC = 5
VOICE_PHRASE_TIME_LIMIT_SEC = 6

# --- AI log analysis ---
# If an ANTHROPIC_API_KEY environment variable is present, the log analyzer
# will use the Claude API for richer natural-language explanations.
# Otherwise it falls back to a built-in rule-based explainer (no internet required).
ANTHROPIC_MODEL = "claude-sonnet-4-6"
USE_AI_LOG_EXPLANATIONS = bool(os.environ.get("ANTHROPIC_API_KEY"))
