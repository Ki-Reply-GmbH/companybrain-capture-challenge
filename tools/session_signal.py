"""Simulate the final's runner signals while testing your pipeline.

Usage:
    python tools/session_signal.py start   # creates $CB_CONTROL_DIR/session.start
    python tools/session_signal.py end     # creates $CB_CONTROL_DIR/session.end
    python tools/session_signal.py reset   # removes both files

CB_CONTROL_DIR defaults to ./control.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in {"start", "end", "reset"}:
        print(__doc__)
        return 2
    control = Path(os.environ.get("CB_CONTROL_DIR", "control"))
    control.mkdir(parents=True, exist_ok=True)
    if argv[0] == "reset":
        for name in ("session.start", "session.end"):
            (control / name).unlink(missing_ok=True)
        print(f"reset {control}")
        return 0
    path = control / f"session.{argv[0]}"
    path.write_text(f"{time.time():.3f}\n", encoding="utf-8")
    print(f"created {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
