"""Where frames come from: the live screen, or a recording (tools/record.py or any folder of frames)."""

from __future__ import annotations

import bisect
import json
import platform
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from PIL import Image


@dataclass
class Frame:
    t: float                    # seconds since Record
    image: Image.Image
    window_title: str | None    # active window title, if the OS gives it to us
    process: str | None         # active process name, if the OS gives it to us


# ------------------------------------------------------------------ active window

def active_window() -> tuple[str | None, str | None]:
    """Return (window title, process name) of the foreground window. Allowed input per the run contract."""
    system = platform.system()
    try:
        if system == "Windows":
            return _active_window_windows()
        if system == "Linux":
            return _active_window_linux()
        if system == "Darwin":
            return _active_window_macos()
    except Exception:  # never let window lookup kill the capture loop
        pass
    return None, None


def _active_window_windows() -> tuple[str | None, str | None]:
    import ctypes
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        process = psutil.Process(pid.value).name()
    except psutil.Error:
        process = None
    return buf.value or None, process


def _active_window_linux() -> tuple[str | None, str | None]:
    import psutil

    title = subprocess.run(["xdotool", "getactivewindow", "getwindowname"],
                           capture_output=True, text=True, timeout=1).stdout.strip()
    pid = subprocess.run(["xdotool", "getactivewindow", "getwindowpid"],
                         capture_output=True, text=True, timeout=1).stdout.strip()
    process = psutil.Process(int(pid)).name() if pid.isdigit() else None
    return title or None, process


def _active_window_macos() -> tuple[str | None, str | None]:
    script = ('tell application "System Events" to set p to first application process whose frontmost is true\n'
              'set n to name of p\n'
              'try\n set w to name of front window of p\non error\n set w to ""\nend try\n'
              'return n & "|" & w')
    out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=2).stdout.strip()
    process, _, title = out.partition("|")
    return title or None, process or None


# ------------------------------------------------------------------ sources

class ScreenSource:
    """Live capture of the primary monitor with mss."""

    def __init__(self, t0: float):
        import mss

        self._sct = mss.mss()
        self._monitor = self._sct.monitors[1]
        self._t0 = t0

    def grab(self) -> Frame:
        shot = self._sct.grab(self._monitor)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        title, process = active_window()
        return Frame(t=time.time() - self._t0, image=image, window_title=title, process=process)


class RecordingSource:
    """Replay a recording instead of the live screen.

    A recording is a folder from tools/record.py: frames plus meta.jsonl, one line per frame with
    t (seconds since Record), file, window_title, process. Any plain folder of frames works too
    (e.g. ffmpeg -i session.mp4 -vf fps=1 frames/%06d.png); then t = i / fps and window titles are unknown.

    Two ways to use it:
        for frame in source: ...   as fast as possible, to iterate on extraction quality
        source.grab()              the frame "on screen" right now, to simulate a live session in real time
    """

    def __init__(self, folder: Path, fps: float = 1.0, every_n: int = 1, t0: float | None = None):
        folder = Path(folder)
        meta = folder / "meta.jsonl"
        if meta.exists():
            lines = meta.read_text(encoding="utf-8").splitlines()
            self.entries = [json.loads(line) for line in lines if line.strip()]
        else:
            paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
            self.entries = [{"t": i / fps, "file": p.name} for i, p in enumerate(paths)]
        if not self.entries:
            raise SystemExit(f"no frames found in {folder}")
        self.folder = folder
        self.every_n = max(1, every_n)
        self._t0 = t0
        self._times = [float(e["t"]) for e in self.entries]
        self._cached: tuple[str | None, Image.Image | None] = (None, None)

    def _frame(self, entry: dict, t: float) -> Frame:
        name = entry["file"]
        if self._cached[0] != name:  # recordings may point several entries at the same file
            with Image.open(self.folder / name) as img:
                self._cached = (name, img.convert("RGB"))
        return Frame(t=t, image=self._cached[1], window_title=entry.get("window_title"), process=entry.get("process"))

    def __iter__(self) -> Iterator[Frame]:
        for i, entry in enumerate(self.entries):
            if i % self.every_n == 0:
                yield self._frame(entry, float(entry["t"]))

    def grab(self) -> Frame:
        elapsed = time.time() - (self._t0 or time.time())
        i = max(0, bisect.bisect_right(self._times, elapsed) - 1)
        return self._frame(self.entries[i], elapsed)

    @property
    def duration(self) -> float:
        n = len(self._times)
        step = (self._times[-1] - self._times[0]) / (n - 1) if n > 1 else 1.0
        return self._times[-1] + step
