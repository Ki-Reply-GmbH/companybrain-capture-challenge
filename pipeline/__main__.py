"""Baseline capture pipeline. Deliberately naive: a working starting point, not a good solution.

Live, as in the final (docs/RUN_CONTRACT.md); easiest via:  python tools/runner.py
    python -m pipeline
    -> loads models, waits for $CB_CONTROL_DIR/session.start (Record), captures until session.end (Stop),
       writes $CB_OUTPUT_DIR/workflow.json and exits.
    With CB_REPLAY_DIR set, a recording is played back in real time instead of the screen.

Replay a recording as fast as possible (iterate on extraction quality):
    python -m pipeline --replay recordings/sample

Pipeline: capture -> privacy filter -> change detection + OCR -> privacy filter -> steps -> workflows.
Every stage lives in its own module; replace whichever you want.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .extract import Extractor
from .privacy import PrivacyFilter
from .settings import Settings
from .sources import Frame, RecordingSource, ScreenSource
from .structure import Step, Structurer


class Pipeline:
    def __init__(self, settings: Settings):
        self.s = settings
        self.extractor = Extractor(settings)   # loads OCR (and VLM) models: happens during warm-up
        self.privacy = PrivacyFilter(settings)
        self.structurer = Structurer(settings)
        self.private_ranges: list[list[float]] = []
        self._last_frame: Frame | None = None
        self._last_private = False

    def process(self, frame: Frame) -> None:
        # Cheapest check first: window title and process name, before any OCR touches the frame.
        if self.privacy.is_private(frame.window_title, frame.process):
            return self._private(frame.t)
        obs = self.extractor.observe(frame)
        if self.privacy.is_private(None, None, obs.top_text):
            return self._private(frame.t)
        if self._last_private and self.private_ranges:
            self.private_ranges[-1][1] = frame.t
        self._last_private = False
        # remember the frame *before* this one: it is the last frame of a step that may close now
        previous = self._last_frame
        self._enrich(self.structurer.add(obs), previous)
        self._last_frame = frame

    def _private(self, t: float) -> None:
        self._close_step()
        if self._last_private and self.private_ranges:
            self.private_ranges[-1][1] = t
        else:
            self.private_ranges.append([t, t])
        self._last_private = True
        self._last_frame = None      # never keep a private frame around
        self.extractor.forget()      # nor text read from it

    def _enrich(self, step: Step | None, frame: Frame | None) -> None:
        """Run the expensive extraction once per step, on its last frame."""
        if step is None or frame is None:
            return
        details = self.extractor.key_frame(frame)
        step.entities.extend(details.pop("entities", []))
        step.details.update(details)

    def _close_step(self) -> None:
        if self.structurer.current is not None:
            self._enrich(self.structurer.close(), self._last_frame)

    def finish(self, session_id: str, started_at: datetime, duration: float) -> dict:
        self._close_step()
        self.extractor.close()
        return {
            "schema_version": "1.0",
            "session_id": session_id,
            "started_at": started_at.isoformat(timespec="seconds"),
            "duration_s": round(duration, 1),
            "pipeline": {
                "name": "baseline",
                "interval_s": self.s.interval_s,
                "ocr": self.s.ocr_engine,
                "full_ocr_on_step_end": self.s.full_ocr_on_step_end,
                "vlm": self.s.vlm_model if self.s.vlm_enabled else None,
            },
            "workflows": self.structurer.workflows(),
            "excluded_segments": [
                {"t_start": round(a, 1), "t_end": round(b, 1), "reason": "private"} for a, b in self.private_ranges
            ],
        }


def _wait_for(path: Path, poll: float = 0.2) -> float:
    while not path.exists():
        time.sleep(poll)
    try:
        return float(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return path.stat().st_mtime


def _write(doc: dict, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "workflow.json"
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)
    try:  # validate if the starter kit is importable (it is when run from the repo root)
        from companybrain.validate import validate_document

        for problem in validate_document(doc):
            print(f"[pipeline] validation: {problem}", file=sys.stderr)
    except ImportError:
        pass
    return target


def _summary(doc: dict) -> str:
    steps = sum(len(w["steps"]) for w in doc["workflows"])
    return f"{len(doc['workflows'])} workflows, {steps} steps, {len(doc['excluded_segments'])} excluded segments"


def run_live(settings: Settings, session_id: str, control: Path, output: Path) -> int:
    pipe = Pipeline(settings)  # warm-up: load models before Record
    replay = os.environ.get("CB_REPLAY_DIR")
    print(f"[pipeline] ready, waiting for {control / 'session.start'}", flush=True)
    started = _wait_for(control / "session.start")
    source = RecordingSource(Path(replay), t0=started) if replay else ScreenSource(t0=started)
    end_file = control / "session.end"
    print(f"[pipeline] recording{' (replaying ' + replay + ')' if replay else ''}", flush=True)
    next_tick = time.time()
    while not end_file.exists():
        pipe.process(source.grab())
        next_tick = max(next_tick + settings.interval_s, time.time())
        time.sleep(max(0.0, next_tick - time.time()))
    stopped = _wait_for(end_file)
    t_stop = time.time()
    doc = pipe.finish(session_id, datetime.fromtimestamp(started, timezone.utc).astimezone(), stopped - started)
    path = _write(doc, output)
    print(f"[pipeline] wrote {path} {time.time() - t_stop:.1f}s after Stop: {_summary(doc)}", flush=True)
    return 0


def run_replay(settings: Settings, session_id: str, folder: Path, fps: float, every_n: int, output: Path) -> int:
    source = RecordingSource(folder, fps=fps, every_n=every_n)
    pipe = Pipeline(settings)
    t0 = time.time()
    for frame in source:
        pipe.process(frame)
    doc = pipe.finish(session_id, datetime.now(timezone.utc).astimezone(), source.duration)
    path = _write(doc, output)
    print(f"[pipeline] replayed {source.duration:.0f}s of session in {time.time() - t0:.1f}s: {_summary(doc)}")
    print(f"[pipeline] look at it:  python -m companybrain.show {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--session-id", default=os.environ.get("CB_SESSION_ID", "session"))
    parser.add_argument("--control", type=Path, default=Path(os.environ.get("CB_CONTROL_DIR", "control")))
    parser.add_argument("--output", type=Path, default=Path(os.environ.get("CB_OUTPUT_DIR", "output")))
    parser.add_argument("--replay", type=Path, help="recording folder: process it as fast as possible, then exit")
    parser.add_argument("--every", type=int, default=2, help="replay: use every n-th recorded frame (default 2)")
    parser.add_argument("--fps", type=float, default=1.0, help="replay of a plain frames folder without meta.jsonl")
    parser.add_argument("--interval", type=float, help="live: seconds between screenshots")
    parser.add_argument("--ocr", choices=["rapidocr", "tesseract", "none"], help="OCR engine")
    parser.add_argument("--vlm", metavar="MODEL", help="describe key frames with a local VLM from models/MODEL")
    args = parser.parse_args(argv)

    settings = Settings()
    if args.interval:
        settings.interval_s = args.interval
    if args.ocr:
        settings.ocr_engine = args.ocr
    if args.vlm:
        settings.vlm_enabled, settings.vlm_model = True, args.vlm
    if args.replay:
        return run_replay(settings, args.session_id, args.replay, args.fps, args.every, args.output)
    return run_live(settings, args.session_id, args.control, args.output)


if __name__ == "__main__":
    sys.exit(main())
