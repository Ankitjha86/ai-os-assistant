# AI OS Assistant

A Windows desktop application that monitors running processes in real time,
detects memory leaks, predicts potential crashes before they happen, offers
plain-language optimization suggestions, explains system logs in plain
English, and supports voice-command PC control.

Built with Python, PyQt5, and `psutil`.

## Features

| Feature | Module |
|---|---|
| Real-time process monitoring (CPU, memory, threads, handles) | `core/process_monitor.py` |
| Memory leak detection (trend-based heuristic) | `core/crash_predictor.py` |
| Crash-risk prediction / scoring per process | `core/crash_predictor.py` |
| Background optimization suggestions | `core/optimizer.py` |
| Plain-language log analysis (rule-based + optional AI) | `core/log_analyzer.py` |
| Voice-command PC control | `core/voice_control.py` |
| Desktop GUI (Dashboard / Processes / Suggestions / Logs / Voice tabs) | `gui/main_window.py` |

## Project structure

```
ai-os-assistant/
├── main.py                  # entry point
├── requirements.txt
├── core/
│   ├── process_monitor.py   # psutil-based sampling, runs on a QThread
│   ├── crash_predictor.py   # leak detection + crash risk scoring (pure logic, testable headlessly)
│   ├── optimizer.py         # rule-based suggestion engine
│   ├── log_analyzer.py      # Windows Event Log reader + explanations (AI or rule-based)
│   └── voice_control.py     # speech recognition + PC control actions
├── gui/
│   └── main_window.py       # PyQt5 tabs wiring everything together
├── utils/
│   └── config.py            # all thresholds / tunables in one place
└── logs/                    # app's own log file (for the log analyzer fallback)
```

## Setup

1. **Install dependencies** (Windows recommended for full functionality):
   ```
   pip install -r requirements.txt
   ```
   Notes:
   - `pywin32` is only installed on Windows and is required for reading the
     real Windows Event Log and for `num_handles()` process info.
   - `PyAudio` can be tricky to install on Windows — if `pip install pyaudio`
     fails, install a prebuilt wheel matching your Python version, or run
     `pip install pipwin && pipwin install pyaudio`.
   - Voice control and AI log explanations are **optional** — the rest of
     the app runs fine without a microphone or an API key.

2. **(Optional) Enable AI-powered log explanations**:
   ```
   set ANTHROPIC_API_KEY=your-key-here      # Windows cmd
   $env:ANTHROPIC_API_KEY="your-key-here"   # PowerShell
   ```
   Without a key, the app automatically uses its built-in rule-based
   explainer — no internet connection required.

3. **Run it**:
   ```
   python main.py
   ```

## How the crash prediction works

`crash_predictor.py` keeps a rolling window of samples per process
(`utils/config.HISTORY_WINDOW_SIZE`, default 30 samples) and scores risk from
four signals: sustained high CPU, high share of system RAM, excessive open
handles, and a detected memory-leak trend. Each contributes points to a 0–100
risk score, bucketed into low / medium / high / critical. This is intentionally
transparent and threshold-based rather than a black-box model — every
`CrashRisk.reasons` entry tells you exactly why a process was flagged, and the
thresholds are all in `utils/config.py` if you want to tune sensitivity.

Memory leak detection uses a lightweight least-squares slope over the
per-process memory history, with a confidence rating based on how consistently
memory rises sample-over-sample (to avoid false positives from a single spike).

## Extending it

- **Auto-kill / auto-restart**: the app currently only *suggests* actions —
  wiring `optimizer.Suggestion` items to an actual "Terminate process" button
  in `ProcessesTab` is a natural next step (use `psutil.Process(pid).terminate()`).
- **Offline voice recognition**: swap `speech_recognition`'s Google Web Speech
  backend in `voice_control.py` for `Vosk` if you need it to work without
  internet.
- **Persistent history / charts**: add a small SQLite log of system snapshots
  to `logs/` and plot trends over days, not just the current session.
- **System tray mode**: wrap `MainWindow` with `QSystemTrayIcon` to run
  minimized in the background instead of always showing the full window.

## Resume blurb this maps to

> Built a desktop application that monitors running processes in real time,
> detects memory leaks, and predicts potential app crashes before they occur.
> Implemented background optimization suggestions and voice-command-based PC
> control, combining system programming with AI-driven automation. Developed
> log analysis capability to automatically explain system issues in plain
> language, improving troubleshooting speed.
