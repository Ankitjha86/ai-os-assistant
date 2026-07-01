"""
AI Operating System Assistant
==============================
Entry point. Run with:

    python main.py

Requires PyQt5 + psutil at minimum (see requirements.txt). Voice control and
AI-powered log explanations degrade gracefully if their optional
dependencies (SpeechRecognition/PyAudio/pyttsx3, ANTHROPIC_API_KEY) aren't
available — the rest of the app still works.
"""

import sys
from PyQt5.QtWidgets import QApplication

from gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
