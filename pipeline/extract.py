"""Turn frames into observations: change detection, URL from the address bar, entities from text.

This is the part most worth replacing: better OCR crops, a small VLM on key frames,
UI element detection, ... Keep the Observation shape and the rest of the pipeline keeps working.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from .settings import Settings
from .sources import Frame

try:
    import pytesseract

    _WIN_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if shutil.which("tesseract") is None and _WIN_TESSERACT.exists():
        pytesseract.pytesseract.tesseract_cmd = str(_WIN_TESSERACT)
except ImportError:  # OCR is optional
    pytesseract = None

_URL = re.compile(
    r"(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/[^\s\"'<>|]*)?)", re.I
)
_ENTITY_PATTERNS: dict[str, re.Pattern] = {
    "pull_request": re.compile(r"(?:pull request|PR)\s*#(\d+)", re.I),
    "issue": re.compile(r"(?:issue)\s*#(\d+)", re.I),
    "number_ref": re.compile(r"(?<![\w#])#(\d{1,6})\b"),
    "date": re.compile(r"\b(\d{1,2}\.\d{1,2}\.\d{2,4}|\d{4}-\d{2}-\d{2})\b"),
    "cost_center": re.compile(r"(?:cost cent(?:er|re)|kostenstelle)\D{0,5}(\d{3,8})", re.I),
}


@dataclass
class Observation:
    t: float
    window_title: str | None
    process: str | None
    url: str | None
    top_text: str               # what was read in the browser bar / title area
    changed: bool               # visually different from the previous frame
    entities: list[dict] = field(default_factory=list)


def dhash(image: Image.Image, size: int) -> int:
    """Difference hash: tiny, fast fingerprint for 'did the screen change?'."""
    small = ImageOps.grayscale(image).resize((size + 1, size), Image.Resampling.BILINEAR)
    px = list(small.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            left = px[row * (size + 1) + col]
            right = px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (left > right)
    return bits


def _ocr(image: Image.Image, psm: int = 6) -> str:
    if pytesseract is None:
        return ""
    return pytesseract.image_to_string(ImageOps.grayscale(image), config=f"--psm {psm}")


def find_url(text: str) -> str | None:
    for match in _URL.finditer(text):
        candidate = match.group(1).rstrip(".,;:)")
        if "/" in candidate or candidate.count(".") >= 2:
            return "https://" + candidate
    return None


def find_entities(text: str) -> list[dict]:
    found: dict[tuple[str, str], dict] = {}
    for etype, pattern in _ENTITY_PATTERNS.items():
        for m in pattern.finditer(text):
            value = f"#{m.group(1)}" if etype in {"pull_request", "issue", "number_ref"} else m.group(1)
            key = ("number_ref" if etype in {"pull_request", "issue"} else etype, value)
            # a typed match (PR / issue) wins over the generic '#123'
            if key not in found or etype != "number_ref":
                found[key] = {"type": etype, "value": value}
    return list(found.values())


class Extractor:
    def __init__(self, settings: Settings):
        self.s = settings
        self._last_hash: int | None = None
        self._last_top_hash: int | None = None
        self._last_ocr_t: float = float("-inf")
        self._last_key: tuple | None = None
        self._last_url: str | None = None
        self._last_top: str = ""

    def observe(self, frame: Frame) -> Observation:
        w, hgt = frame.image.size
        top = frame.image.crop((0, 0, w, int(hgt * self.s.address_bar_fraction)))
        h, top_h = dhash(frame.image, self.s.hash_size), dhash(top, self.s.hash_size)
        changed = (
            self._last_hash is None
            or bin(h ^ self._last_hash).count("1") >= self.s.change_threshold
            or bin(top_h ^ self._last_top_hash).count("1") >= self.s.change_threshold
        )
        self._last_hash, self._last_top_hash = h, top_h
        key = (frame.window_title, frame.process)

        # Only OCR when something changed (or now and then): the main CPU saver of this baseline.
        stale = frame.t - self._last_ocr_t >= self.s.refresh_s
        if self.s.ocr_enabled and (changed or stale or key != self._last_key):
            self._last_top = " ".join(_ocr(top, psm=6).split())
            self._last_url = find_url(self._last_top)
            self._last_ocr_t = frame.t
        self._last_key = key

        return Observation(
            t=frame.t, window_title=frame.window_title, process=frame.process,
            url=self._last_url, top_text=self._last_top, changed=changed,
        )

    def entities_from_frame(self, frame: Frame) -> list[dict]:
        if not (self.s.ocr_enabled and self.s.full_ocr_on_step_end):
            return []
        return find_entities(_ocr(frame.image, psm=3))
