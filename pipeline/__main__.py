"""Baseline capture pipeline. Deliberately naive: a working starting point, not a good solution.

Live (as in the final, see docs/RUN_CONTRACT.md):
    python -m pipeline
    -> waits for $CB_CONTROL_DIR/session.start (Record), captures until session.end (Stop),
       writes $CB_OUTPUT_DIR/workflow.json and exits.

Replay a recording (fast iteration on extraction):
    ffmpeg -i session.mp4 -vf fps=1 frames/%06d.png
    python -m pipeline --replay frames --fps 1 --every 2

Pipeline: capture -> change detection -> URL/text extraction -> privacy filter -> steps -> workflows.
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
from .sources import FolderSource, Frame, ScreenSource
from .structure import Structurer


class Pipeline:
    def __init__(self, settings: Settings):
        self.s = settings
        self.extractor = Extractor(settings)
        self.privacy = PrivacyFilter(settings)
        self.structurer = Structurer(settings)
        self.private_ranges: list[list[float]] = []
        self._last_frame: Frame | None = None
        self._last_private = False

    def process(self, frame: Frame) -> None:
        obs = self.extractor.observe(frame)
        if self.privacy.is_private(obs.window_title, obs.process, obs.top_text):
            self._close_step()
            if self._last_private and self.private_ranges:
                self.private_ranges[-1][1] = frame.t
            else:
                self.private_ranges.append([frame.t, frame.t])
            self._last_private = True
            self._last_frame = None      # never keep a private frame around
            return
        if self._last_private and self.private_ranges:
            self.private_ranges[-1][1] = frame.t
        self._last_private = False
        # remember the frame *before* this one: it is the last frame of a step that may close now
        previous = self._last_frame
        closed = self.structurer.add(obs)
        if closed is not None and previous is not None:
            closed.entities.extend(self.extractor.entities_from_frame(previous))
        self._last_frame = frame

    def _close_step(self) -> None:
        if self.structurer.current is None:
            return
        last = self._last_frame
        closed = self.structurer.close()
        if closed is not None and last is not None:
            closed.entities.extend(self.extractor.entities_from_frame(last))

    def finish(self, session_id: str, started_at: datetime, duration: float) -> dict:
        self._close_step()
        return {
            "schema_version": "1.0",
            "session_id": session_id,
            "started_at": started_at.isoformat(timespec="seconds"),
            "duration_s": round(duration, 1),
            "pipeline": {
                "name": "baseline",
                "interval_s": self.s.interval_s,
                "ocr": self.s.ocr_enabled,
                "full_ocr_on_step_end": self.s.full_ocr_on_step_end,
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

        problems = validate_document(doc)
        for p in problems:
            print(f"[pipeline] validation: {p}", file=sys.stderr)
    except ImportError:
        pass
    return target


def _peak_rss_mb() -> float | None:
    try:
        import psutil

        me = psutil.Process()
        procs = [me, *me.children(recursive=True)]
        rss = sum(getattr(p.memory_info(), "peak_wset", p.memory_info().rss) for p in procs)
        return rss / 1e6
    except Exception:
        return None


def run_live(settings: Settings, session_id: str, control: Path, output: Path) -> int:
    print(f"[pipeline] waiting for {control / 'session.start'}")
    started = _wait_for(control / "session.start")
    pipe = Pipeline(settings)
    source = ScreenSource(t0=started)
    end_file = control / "session.end"
    print("[pipeline] recording")
    next_tick = time.time()
    while not end_file.exists():
        pipe.process(source.grab())
        next_tick += settings.interval_s
        time.sleep(max(0.0, next_tick - time.time()))
    stopped = _wait_for(end_file)
    t_stop = time.time()
    doc = pipe.finish(session_id, datetime.fromtimestamp(started, timezone.utc).astimezone(), stopped - started)
    path = _write(doc, output)
    print(f"[pipeline] wrote {path} {time.time() - t_stop:.1f}s after Stop; process RSS now {_peak_rss_mb() or 0:.0f} MB")
    return 0


def run_replay(settings: Settings, session_id: str, folder: Path, fps: float, every_n: int, output: Path) -> int:
    source = FolderSource(folder, fps=fps, every_n=every_n)
    pipe = Pipeline(settings)
    t0 = time.time()
    for frame in source:
        pipe.process(frame)
    doc = pipe.finish(session_id, datetime.now(timezone.utc).astimezone(), source.duration)
    path = _write(doc, output)
    print(f"[pipeline] replayed {len(source.paths)} frames ({source.duration:.0f}s of session) "
          f"in {time.time() - t0:.1f}s -> {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--session-id", default=os.environ.get("CB_SESSION_ID", "session"))
    parser.add_argument("--control", type=Path, default=Path(os.environ.get("CB_CONTROL_DIR", "control")))
    parser.add_argument("--output", type=Path, default=Path(os.environ.get("CB_OUTPUT_DIR", "output")))
    parser.add_argument("--interval", type=float, help="seconds between screenshots (live)")
    parser.add_argument("--no-ocr", action="store_true", help="window titles only, no Tesseract")
    parser.add_argument("--replay", type=Path, help="folder of frames instead of the live screen")
    parser.add_argument("--fps", type=float, default=1.0, help="frame rate of the replay folder")
    parser.add_argument("--every", type=int, default=1, help="replay: use every n-th frame")
    args = parser.parse_args(argv)

    settings = Settings()
    if args.interval:
        settings.interval_s = args.interval
    if args.no_ocr:
        settings.ocr_enabled = False
    if args.replay:
        return run_replay(settings, args.session_id, args.replay, args.fps, args.every, args.output)
    return run_live(settings, args.session_id, args.control, args.output)


if __name__ == "__main__":
    sys.exit(main())
