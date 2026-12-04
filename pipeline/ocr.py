"""OCR engines behind one small interface: image -> list[TextLine] (text + box + score).

    rapidocr   default. PaddleOCR models on ONNX Runtime, pure pip, models ship inside the wheel.
    tesseract  needs `pip install pytesseract` plus the Tesseract binary.
    none       no OCR at all: the pipeline works from window titles only.

Add your own engine (PaddleOCR, a VLM doing OCR, ...): write a class with read(image) -> list[TextLine]
and register it in ENGINES. Boxes are in pixels of the image you pass in, so a crop keeps its own coordinates.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .settings import Settings


@dataclass
class TextLine:
    text: str
    box: tuple[int, int, int, int]  # x0, y0, x1, y1
    score: float


def lines_to_text(lines: list[TextLine]) -> str:
    """Join lines in reading order (top to bottom, left to right)."""
    ordered = sorted(lines, key=lambda ln: (round(ln.box[1] / 12), ln.box[0]))
    return "\n".join(ln.text for ln in ordered)


class NoOcr:
    def read(self, image: Image.Image) -> list[TextLine]:
        return []


class RapidOcrEngine:
    """RapidOCR 3.x (~30 MB of ONNX models in the wheel). Keep one instance for the whole session."""

    def __init__(self, settings: Settings):
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(params={
            "Global.log_level": "warning",
            "Global.use_cls": False,  # screen text is upright; the angle classifier only costs time
            # Only ever shrink images for text detection. The library default (limit_type "min") blows a
            # 1920x119 address-bar crop up to ~12000 px wide and costs ~1 GB of RAM.
            "Det.limit_type": "max",
            "Det.limit_side_len": settings.ocr_max_side,
            "EngineConfig.onnxruntime.intra_op_num_threads": settings.ocr_threads,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })

    def read(self, image: Image.Image) -> list[TextLine]:
        import numpy as np

        result = self._ocr(np.asarray(image.convert("RGB")))
        if result is None or result.boxes is None or result.txts is None:
            return []
        lines = []
        for box, text, score in zip(result.boxes, result.txts, result.scores):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            lines.append(TextLine(text, (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))), float(score)))
        return lines


class TesseractEngine:
    def __init__(self, settings: Settings):
        import pytesseract

        win_default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if shutil.which("tesseract") is None and win_default.exists():
            pytesseract.pytesseract.tesseract_cmd = str(win_default)
        self._t = pytesseract

    def read(self, image: Image.Image) -> list[TextLine]:
        data = self._t.image_to_data(image.convert("L"), config="--psm 11", output_type=self._t.Output.DICT)
        groups: dict[tuple, list[int]] = {}
        for i, word in enumerate(data["text"]):
            if word.strip() and float(data["conf"][i]) >= 0:
                groups.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
        lines = []
        for idx in groups.values():
            x0 = min(data["left"][i] for i in idx)
            y0 = min(data["top"][i] for i in idx)
            x1 = max(data["left"][i] + data["width"][i] for i in idx)
            y1 = max(data["top"][i] + data["height"][i] for i in idx)
            text = " ".join(data["text"][i] for i in idx)
            score = sum(float(data["conf"][i]) for i in idx) / len(idx) / 100
            lines.append(TextLine(text, (x0, y0, x1, y1), score))
        return lines


ENGINES = {"rapidocr": RapidOcrEngine, "tesseract": TesseractEngine, "none": lambda settings: NoOcr()}


def make_engine(settings: Settings):
    if settings.ocr_engine not in ENGINES:
        raise SystemExit(f"unknown ocr_engine {settings.ocr_engine!r}, choose from {sorted(ENGINES)}")
    try:
        return ENGINES[settings.ocr_engine](settings)
    except ImportError as exc:
        raise SystemExit(f"ocr_engine {settings.ocr_engine!r} needs a package that is not installed: {exc}")
