"""
main_window.py
---------------
Main application window. Wires together:
  - ProcessMonitorThread (live process/system sampling)
  - crash_predictor (leak detection + risk scoring)
  - optimizer (suggestions)
  - log_analyzer (plain-language log explanations)
  - VoiceControlThread (voice-command PC control)

Layout: a QTabWidget with Dashboard / Processes / Suggestions / Logs / Voice tabs.
"""

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QLabel, QTableWidget, QTableWidgetItem, QProgressBar, QPushButton,
    QListWidget, QListWidgetItem, QTextEdit, QGroupBox, QHeaderView,
    QStatusBar,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from core.process_monitor import ProcessMonitorThread, ProcessSample
from core.crash_predictor import detect_memory_leak, rank_top_risks
from core.optimizer import all_suggestions, Suggestion
from core.log_analyzer import get_recent_entries, explain, LogExplanation
from core.voice_control import VoiceControlThread
from utils.config import APP_NAME, APP_VERSION

SEVERITY_COLORS = {
    "critical": QColor("#ff4d4f"),
    "high": QColor("#ff4d4f"),
    "warning": QColor("#faad14"),
    "medium": QColor("#faad14"),
    "info": QColor("#8c8c8c"),
    "low": QColor("#52c41a"),
}


class DashboardTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)

        title = QLabel(f"{APP_NAME}  •  v{APP_VERSION}")
        title.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(title)

        self.cpu_bar = self._make_metric("CPU Usage")
        self.mem_bar = self._make_metric("Memory Usage")
        self.disk_bar = self._make_metric("Disk Usage")

        for bar_group in (self.cpu_bar, self.mem_bar, self.disk_bar):
            layout.addWidget(bar_group["group"])

        self.top_risk_label = QLabel("Top process risks will appear here once monitoring starts.")
        self.top_risk_label.setWordWrap(True)
        layout.addWidget(self.top_risk_label)

        layout.addStretch()

    def _make_metric(self, name):
        group = QGroupBox(name)
        v = QVBoxLayout(group)
        bar = QProgressBar()
        bar.setRange(0, 100)
        v.addWidget(bar)
        return {"group": group, "bar": bar}

    def update_system(self, snapshot: dict):
        self.cpu_bar["bar"].setValue(int(snapshot["cpu_percent"]))
        self.mem_bar["bar"].setValue(int(snapshot["memory_percent"]))
        self.disk_bar["bar"].setValue(int(snapshot["disk_percent"]))

    def update_top_risks(self, risks):
        if not risks:
            self.top_risk_label.setText("No elevated crash-risk processes detected.")
            return
        lines = [f"⚠ {r.name} (PID {r.pid}) — {r.risk_level.upper()} risk: {'; '.join(r.reasons)}"
                 for r in risks if r.risk_level in ("medium", "high", "critical")]
        self.top_risk_label.setText("\n".join(lines) if lines else "No elevated crash-risk processes detected.")


class ProcessesTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["PID", "Name", "CPU %", "Memory (MB)", "Threads", "Status"]
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSortingEnabled(True)
        layout.addWidget(self.table)

    def update_samples(self, samples: list):
        samples_sorted = sorted(samples, key=lambda s: s.memory_mb, reverse=True)[:150]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(samples_sorted))
        for row, s in enumerate(samples_sorted):
            values = [str(s.pid), s.name, f"{s.cpu_percent:.1f}", f"{s.memory_mb:.1f}",
                      str(s.num_threads), s.status]
            for col, val in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(val))
        self.table.setSortingEnabled(True)


class SuggestionsTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        layout.addWidget(QLabel("Optimization suggestions (auto-updated):"))
        layout.addWidget(self.list_widget)

    def update_suggestions(self, suggestions: list):
        self.list_widget.clear()
        if not suggestions:
            self.list_widget.addItem("✅ No issues detected — system looks healthy.")
            return
        for s in suggestions:
            item = QListWidgetItem(f"[{s.severity.upper()}] {s.title}\n{s.detail}")
            item.setForeground(SEVERITY_COLORS.get(s.severity, QColor("black")))
            self.list_widget.addItem(item)


class LogsTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.refresh_btn = QPushButton("Analyze Recent Logs")
        controls.addWidget(self.refresh_btn)
        controls.addStretch()
        layout.addLayout(controls)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

        self.refresh_btn.clicked.connect(self.run_analysis)

    def run_analysis(self):
        self.output.clear()
        entries = get_recent_entries(max_entries=15)
        if not entries:
            self.output.setPlainText(
                "No log entries found. On Windows this reads the Application/System "
                "Event Log; run as admin for full access, or point log_analyzer at a "
                "custom log file for testing."
            )
            return
        blocks = []
        for entry in entries:
            exp: LogExplanation = explain(entry)
            blocks.append(
                f"[{entry.level}] {entry.source} (Event {entry.event_id})\n"
                f"  Plain language: {exp.plain_language}\n"
                f"  Likely cause:   {exp.likely_cause}\n"
                f"  Suggested fix:  {exp.suggested_fix}\n"
                f"  (explained via: {exp.engine})\n"
            )
        self.output.setPlainText("\n".join(blocks))


class VoiceTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)

        self.status_label = QLabel("Voice control: stopped")
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        self.start_btn = QPushButton("Start Listening")
        self.stop_btn = QPushButton("Stop Listening")
        self.stop_btn.setEnabled(False)
        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.stop_btn)
        layout.addLayout(btn_row)

        layout.addWidget(QLabel("Try saying: \"open notepad\", \"lock the computer\", \"empty recycle bin\""))

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        layout.addWidget(self.transcript)

        self.voice_thread = None
        self.start_btn.clicked.connect(self.start_listening)
        self.stop_btn.clicked.connect(self.stop_listening)

    def start_listening(self):
        self.voice_thread = VoiceControlThread()
        self.voice_thread.heard_text.connect(self._on_heard)
        self.voice_thread.command_executed.connect(self._on_command)
        self.voice_thread.status_changed.connect(self._on_status)
        self.voice_thread.start()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)

    def stop_listening(self):
        if self.voice_thread:
            self.voice_thread.stop()
        self.status_label.setText("Voice control: stopped")
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)

    def _on_heard(self, phrase: str):
        self.transcript.append(f"Heard: \"{phrase}\"")

    def _on_command(self, phrase: str, matched: bool):
        self.transcript.append("  -> Command executed." if matched else "  -> No matching command.")

    def _on_status(self, status: str):
        self.status_label.setText(f"Voice control: {status}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1000, 700)

        self.dashboard_tab = DashboardTab()
        self.processes_tab = ProcessesTab()
        self.suggestions_tab = SuggestionsTab()
        self.logs_tab = LogsTab()
        self.voice_tab = VoiceTab()

        tabs = QTabWidget()
        tabs.addTab(self.dashboard_tab, "Dashboard")
        tabs.addTab(self.processes_tab, "Processes")
        tabs.addTab(self.suggestions_tab, "Suggestions")
        tabs.addTab(self.logs_tab, "Logs")
        tabs.addTab(self.voice_tab, "Voice Control")
        self.setCentralWidget(tabs)

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Starting monitoring…")

        self.monitor_thread = ProcessMonitorThread()
        self.monitor_thread.samples_ready.connect(self.on_samples)
        self.monitor_thread.system_ready.connect(self.on_system_snapshot)
        self.monitor_thread.start()

        self._latest_samples = []

    def on_samples(self, samples: list):
        self._latest_samples = samples
        self.processes_tab.update_samples(samples)

        histories = {s.pid: self.monitor_thread.sampler.get_history(s.pid) for s in samples}
        risks = rank_top_risks(histories, top_n=10)
        leaks = [v for v in (detect_memory_leak(h) for h in histories.values()) if v]

        self.dashboard_tab.update_top_risks(risks)
        self.suggestions_tab.update_suggestions(
            all_suggestions(self._last_snapshot if hasattr(self, "_last_snapshot") else {
                "memory_percent": 0, "memory_used_gb": 0, "memory_total_gb": 0,
                "cpu_percent": 0, "disk_percent": 0,
            }, risks, leaks)
        )
        self.statusBar().showMessage(f"Monitoring {len(samples)} processes")

    def on_system_snapshot(self, snapshot: dict):
        self._last_snapshot = snapshot
        self.dashboard_tab.update_system(snapshot)

    def closeEvent(self, event):
        self.monitor_thread.stop()
        if self.voice_tab.voice_thread:
            self.voice_tab.voice_thread.stop()
        event.accept()
