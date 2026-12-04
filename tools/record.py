"""Record a development session: screenshots plus active window title and process name, for replay.

    python tools/record.py recordings/review-01            # Ctrl+C to stop
    python tools/record.py recordings/review-01 --fps 2

Then iterate on it as often as you like:
    python -m pipeline --replay recordings/review-01        # as fast as possible, for extraction quality
    python tools/runner.py --replay recordings/review-01    # in real time, with RAM / CPU measurement

Unchanged frames are not saved twice, so idle time costs no disk. Frames are JPEG (quality 90) unless
--png. Only record test accounts. Put text from your private segments into
recordings/<name>/private_strings.txt (one per line) and the leak check in tools/runner.py and
companybrain.show picks it up.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from PIL import ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.sources import ScreenSource  # noqa: E402


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="new folder, e.g. recordings/review-01")
    parser.add_argument("--fps", type=float, default=1.0, help="frames per second (default 1)")
    parser.add_argument("--png", action="store_true", help="lossless PNG instead of JPEG (bigger)")
    args = parser.parse_args(argv)

    if (args.out / "meta.jsonl").exists():
        raise SystemExit(f"{args.out} already contains a recording; pick a new folder")
    args.out.mkdir(parents=True, exist_ok=True)
    ext = "png" if args.png else "jpg"
    source = ScreenSource(t0=time.time())
    print(f"recording to {args.out} at {args.fps:g} fps. Ctrl+C to stop.")

    frames = saved = 0
    last_image, last_name = None, None
    next_tick = time.time()
    with open(args.out / "meta.jsonl", "w", encoding="utf-8") as meta:
        try:
            while True:
                frame = source.grab()
                if last_image is None or ImageChops.difference(frame.image, last_image).getbbox() is not None:
                    last_name = f"{frames:06d}.{ext}"
                    frame.image.save(args.out / last_name, **({} if args.png else {"quality": 90}))
                    last_image = frame.image
                    saved += 1
                meta.write(json.dumps({"t": round(frame.t, 2), "file": last_name, "window_title": frame.window_title,
                                       "process": frame.process}, ensure_ascii=False) + "\n")
                meta.flush()
                frames += 1
                if frames % 60 == 0:
                    print(f"  {frame.t / 60:.0f} min, {saved} distinct frames", flush=True)
                next_tick = max(next_tick + 1 / args.fps, time.time())
                time.sleep(max(0.0, next_tick - time.time()))
        except KeyboardInterrupt:
            pass
    print(f"\nstopped: {frames} frames ({saved} distinct) in {args.out}")
    print(f"next:  python -m pipeline --replay {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
