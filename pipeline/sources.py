"""Where frames come from: the live screen, or a folder of frames extracted from a recording."""

from __future__ import annotations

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


class FolderSource:
    """Replay frames from a folder, e.g. made with: ffmpeg -i session.mp4 -vf fps=1 frames/%06d.png

    Frame i gets the timestamp i / fps. Window title and process are unknown in replay,
    so the pipeline falls back to what it can read on screen.
    """

    def __init__(self, folder: Path, fps: float, every_n: int = 1):
        self.paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
        if not self.paths:
            raise SystemExit(f"no frames found in {folder}")
        self.fps = fps
        self.every_n = max(1, every_n)

    def __iter__(self) -> Iterator[Frame]:
        for i, path in enumerate(self.paths):
            if i % self.every_n:
                continue
            with Image.open(path) as img:
                yield Frame(t=i / self.fps, image=img.convert("RGB"), window_title=None, process=None)

    @property
    def duration(self) -> float:
        return len(self.paths) / self.fps
