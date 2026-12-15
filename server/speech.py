"""Speech to text on this machine, using whisper.cpp's own small HTTP server as a child process.

scripts/get-whisper.ps1 downloads the program and a model to engine/whisper. The browser sends a 16 kHz mono
WAV to app.py, which passes it on. Audio stays in memory: nothing is written to disk and nothing leaves the host.
"""
from __future__ import annotations

import array
import atexit
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

WHISPER = Path(__file__).resolve().parent.parent / "engine" / "whisper"
LANGUAGE = os.environ.get("INTAKE_WHISPER_LANG", "en")  # a language code, or "auto"
RATE = 16000
MAX_SECONDS = 330  # the browser stops at 5 minutes
QUIET = 200        # loudest sample (of 32767) below this means the microphone picked up nothing


class SpeechError(Exception):
    """A problem to show to the person."""


def _find_server() -> Path | None:
    env = os.environ.get("WHISPER_BIN")
    if env:
        return Path(env) if Path(env).exists() else None
    return next(iter(WHISPER.rglob("whisper-server.exe")), None) or next(iter(WHISPER.rglob("whisper-server")), None)


def _find_model() -> Path | None:
    env = os.environ.get("INTAKE_WHISPER_MODEL")
    if env:
        return Path(env) if Path(env).exists() else None
    # Prefer the larger, more accurate model when both are there.
    return next((p for n in ("large-v3-turbo-q5_0", "small") if (p := WHISPER / f"ggml-{n}.bin").exists()), None)


def _check_wav(body: bytes) -> None:
    try:
        with wave.open(io.BytesIO(body)) as w:
            shape = (w.getframerate(), w.getnchannels(), w.getsampwidth())
            seconds = w.getnframes() / (w.getframerate() or 1)
            samples = array.array("h", w.readframes(w.getnframes())) if shape == (RATE, 1, 2) else None
    except (wave.Error, EOFError, ValueError):
        raise SpeechError("That is not a recording this app can read.") from None
    if samples is None:
        raise SpeechError("The recording must be 16 kHz, mono, 16-bit WAV.")
    if seconds > MAX_SECONDS:
        raise SpeechError("That recording is too long. Keep each one under 5 minutes.")
    # Whisper makes up words such as "Thank you" when it is given silence, so stop here.
    if seconds < 0.3 or max(max(samples), -min(samples)) < QUIET:
        raise SpeechError("No speech was heard. Check your microphone and try again.")


class Speech:
    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.lock = threading.Lock()
        self.server, self.model = _find_server(), _find_model()

    @property
    def available(self) -> bool:
        return bool(self.server and self.model)

    def start(self) -> None:
        """Start whisper-server if it is not running. It loads the model once and keeps it in memory."""
        with self.lock:
            if not self.available or (self.proc and self.proc.poll() is None):
                return
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.port = s.getsockname()[1]
            threads = max(1, min(8, (os.cpu_count() or 4) // 2))
            self.proc = subprocess.Popen(
                [str(self.server), "--model", str(self.model), "--host", "127.0.0.1", "--port", str(self.port),
                 "--language", LANGUAGE, "--threads", str(threads), "--suppress-nst"],
                cwd=self.server.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def _wait_ready(self, seconds: int = 60) -> None:
        end = time.time() + seconds
        while time.time() < end and self.proc and self.proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2):
                    return
            except OSError:  # not listening yet, or 503 while the model loads
                time.sleep(0.2)
        raise SpeechError("Dictation could not start. Type your answer instead.")

    def transcribe(self, body: bytes) -> str:
        if not self.available:
            raise SpeechError("Dictation is not set up on this server.")
        _check_wav(body)
        self.start()
        self._wait_ready()
        mark = uuid.uuid4().hex
        form = (f'--{mark}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'
                f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n").encode() + body + f"\r\n--{mark}--\r\n".encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/inference", data=form,
                                     headers={"Content-Type": f"multipart/form-data; boundary={mark}"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                text = json.loads(r.read().decode("utf-8", "replace")).get("text", "")
        except (OSError, ValueError) as e:
            sys.stderr.write(f"whisper-server: {e}\n")
            raise SpeechError("The recording could not be turned into text. Try again.") from e
        text = re.sub(r"\[[A-Z_ ]+\]", " ", text)  # markers such as [BLANK_AUDIO]
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            raise SpeechError("No speech was heard. Check your microphone and try again.")
        return text


speech = Speech()
atexit.register(speech.stop)
