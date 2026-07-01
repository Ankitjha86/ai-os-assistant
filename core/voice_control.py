"""
voice_control.py
-----------------
Listens for voice commands (via microphone) and maps recognized phrases to
PC control actions (open app, lock screen, volume control, system report,
close top process, etc). Runs on a background QThread so the GUI stays
responsive while listening.

Uses SpeechRecognition (Google Web Speech API by default — swap the
recognizer call for an offline engine like Vosk if internet-free operation
is required) and pyttsx3 for text-to-speech responses.
"""

import os
import subprocess
from typing import Callable, Dict, Optional

try:
    import speech_recognition as sr
    _HAS_SR = True
except ImportError:
    _HAS_SR = False

try:
    import pyttsx3
    _HAS_TTS = True
except ImportError:
    _HAS_TTS = False

try:
    from PyQt5.QtCore import QThread, pyqtSignal
    _HAS_QT = True
except ImportError:
    _HAS_QT = False
    class QThread:
        def __init__(self, *a, **kw): pass
    def pyqtSignal(*a, **kw):
        return None

from utils.config import VOICE_LISTEN_TIMEOUT_SEC, VOICE_PHRASE_TIME_LIMIT_SEC


class VoiceActions:
    """Concrete PC-control actions triggered by voice commands (Windows-focused)."""

    @staticmethod
    def lock_pc():
        if os.name == "nt":
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])

    @staticmethod
    def open_app(app_name: str):
        # Uses the Windows 'start' shell command; relies on the app being
        # registered (e.g. "notepad", "calc", "explorer").
        if os.name == "nt":
            subprocess.Popen(f"start {app_name}", shell=True)

    @staticmethod
    def shutdown(delay_sec: int = 30):
        if os.name == "nt":
            subprocess.run(["shutdown", "/s", "/t", str(delay_sec)])

    @staticmethod
    def cancel_shutdown():
        if os.name == "nt":
            subprocess.run(["shutdown", "/a"])

    @staticmethod
    def empty_recycle_bin():
        if os.name == "nt":
            try:
                import winshell
                winshell.recycle_bin().empty(confirm=False, show_progress=False, sound=True)
            except ImportError:
                subprocess.run(
                    ["powershell", "-Command", "Clear-RecycleBin -Force"],
                )


# Maps trigger phrases (substring match, lowercase) -> handler.
# The GUI's system report / process-kill actions get wired in from main_window
# via register_dynamic_commands(), since they depend on live app state.
COMMAND_MAP: Dict[str, Callable] = {
    "lock the computer": VoiceActions.lock_pc,
    "lock pc": VoiceActions.lock_pc,
    "open notepad": lambda: VoiceActions.open_app("notepad"),
    "open calculator": lambda: VoiceActions.open_app("calc"),
    "open file explorer": lambda: VoiceActions.open_app("explorer"),
    "empty recycle bin": VoiceActions.empty_recycle_bin,
    "shut down the computer": VoiceActions.shutdown,
    "cancel shutdown": VoiceActions.cancel_shutdown,
}


def match_command(phrase: str) -> Optional[Callable]:
    phrase = phrase.lower().strip()
    for trigger, handler in COMMAND_MAP.items():
        if trigger in phrase:
            return handler
    return None


class TextToSpeech:
    def __init__(self):
        self.engine = pyttsx3.init() if _HAS_TTS else None

    def say(self, text: str):
        if self.engine:
            self.engine.say(text)
            self.engine.runAndWait()


if _HAS_QT:
    class VoiceControlThread(QThread):
        """
        Continuously listens for a wake word + command, one utterance at a
        time. Emits signals so the GUI can show what was heard and whether
        a command matched.
        """

        heard_text = pyqtSignal(str)
        command_executed = pyqtSignal(str, bool)  # (command phrase, matched?)
        status_changed = pyqtSignal(str)           # "listening" | "idle" | "error"

        def __init__(self, extra_commands: Optional[Dict[str, Callable]] = None, parent=None):
            super().__init__(parent)
            self._running = False
            self.tts = TextToSpeech()
            self.extra_commands = extra_commands or {}
            if not _HAS_SR:
                return
            self.recognizer = sr.Recognizer()
            self.microphone = sr.Microphone()

        def run(self):
            if not _HAS_SR:
                self.status_changed.emit("error: SpeechRecognition/PyAudio not installed")
                return

            self._running = True
            with self.microphone as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=1)

            while self._running:
                self.status_changed.emit("listening")
                try:
                    with self.microphone as source:
                        audio = self.recognizer.listen(
                            source,
                            timeout=VOICE_LISTEN_TIMEOUT_SEC,
                            phrase_time_limit=VOICE_PHRASE_TIME_LIMIT_SEC,
                        )
                    phrase = self.recognizer.recognize_google(audio)
                    self.heard_text.emit(phrase)

                    handler = match_command(phrase) or self._match_extra(phrase)
                    if handler:
                        handler()
                        self.command_executed.emit(phrase, True)
                        self.tts.say("Done.")
                    else:
                        self.command_executed.emit(phrase, False)

                except sr.WaitTimeoutError:
                    continue
                except sr.UnknownValueError:
                    continue
                except Exception as e:
                    self.status_changed.emit(f"error: {e}")
                    continue

            self.status_changed.emit("idle")

        def _match_extra(self, phrase: str) -> Optional[Callable]:
            phrase = phrase.lower().strip()
            for trigger, handler in self.extra_commands.items():
                if trigger in phrase:
                    return handler
            return None

        def stop(self):
            self._running = False
            self.wait(2000)
