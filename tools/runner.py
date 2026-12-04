"""Run your pipeline the way the final does, on your own laptop, and measure it.

    python tools/runner.py                               # live: Enter = Record, Enter = Stop
    python tools/runner.py --duration 600                # live, Stop after 10 minutes
    python tools/runner.py --replay recordings/sample    # feed a recording in real time instead of the screen

Like the runner on the reference laptop, it
  1. starts run.bat (Windows) or run.sh with CB_CONTROL_DIR and CB_OUTPUT_DIR set, and gives it time to warm up,
  2. creates session.start (Record) and later session.end (Stop),
  3. waits until the pipeline exits, and stops it once the lag after Stop reaches the session length,
  4. measures the whole process tree from start to exit: peak RAM, average CPU between Record and Stop,
     lag after Stop, outbound network connections.

Everything lands in runs/<timestamp>/: output/workflow.json, metrics.json and profile.csv
(RAM and CPU every 0.5 s, for your resource chart). Measurements are sampled, so short spikes can be
missed; the reference laptop will give different absolute numbers than your machine.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
WINDOWS = sys.platform == "win32"
LOOPBACK = ("127.", "::1", "0.0.0.0", "::")


class Meter(threading.Thread):
    """Samples RSS and cumulative CPU time of a process tree."""

    def __init__(self, pid: int, every_s: float = 0.5):
        super().__init__(daemon=True)
        self.root = psutil.Process(pid)
        self.every_s = every_s
        self.samples: list[tuple[float, float, float]] = []   # (time, rss bytes, cpu seconds so far)
        self.cpu_by_proc: dict[tuple[int, float], float] = {}  # keeps CPU of children that already exited
        self.remote: set[str] = set()
        self._halt = threading.Event()

    def _tree(self) -> list[psutil.Process]:
        try:
            return [self.root, *self.root.children(recursive=True)]
        except psutil.Error:
            return []

    def run(self) -> None:
        n = 0
        while not self._halt.is_set():
            rss = 0
            for p in self._tree():
                try:
                    with p.oneshot():
                        rss += p.memory_info().rss
                        ct = p.cpu_times()
                        self.cpu_by_proc[(p.pid, p.create_time())] = ct.user + ct.system
                    if n % 4 == 0:
                        conns = getattr(p, "net_connections", None) or p.connections
                        for c in conns(kind="inet"):
                            if c.raddr and not str(c.raddr.ip).startswith(LOOPBACK):
                                self.remote.add(f"{c.raddr.ip}:{c.raddr.port}")
                except psutil.Error:
                    pass
            self.samples.append((time.time(), rss, sum(self.cpu_by_proc.values())))
            n += 1
            self._halt.wait(self.every_s)

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=5)

    def cpu_seconds_at(self, t: float) -> float:
        before = [s for s in self.samples if s[0] <= t]
        return before[-1][2] if before else 0.0


def kill_tree(proc: subprocess.Popen) -> None:
    try:
        parent = psutil.Process(proc.pid)
        procs = [parent, *parent.children(recursive=True)]
    except psutil.Error:
        return
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass


def recording_duration(folder: Path) -> float:
    from pipeline.sources import RecordingSource

    return RecordingSource(folder).duration


def wait_or_enter(prompt: str, seconds: float | None, proc: subprocess.Popen) -> None:
    """Wait for Enter, or for a number of seconds. Returns early if the pipeline died."""
    if seconds is None:
        input(prompt + " ...\n")
        return
    at = datetime.fromtimestamp(time.time() + seconds).strftime("%H:%M:%S")
    print(f"{prompt} at {at} (in {seconds:.0f} s)", flush=True)
    end = time.time() + seconds
    while time.time() < end and proc.poll() is None:
        time.sleep(min(0.5, max(0.0, end - time.time())))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--replay", type=Path, help="recording to play back in real time instead of the live screen")
    parser.add_argument("--duration", type=float, help="seconds between Record and Stop (default: Enter, or the recording length)")
    parser.add_argument("--warmup", type=float, default=15, help="seconds before Record in automatic mode (final: up to 60)")
    parser.add_argument("--cmd", help="start command (default: run.bat on Windows, sh run.sh elsewhere)")
    parser.add_argument("--private", type=Path, help="private strings file for the leak check (default: <replay>/private_strings.txt)")
    args = parser.parse_args(argv)

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO / "runs" / run_id
    control, output = run_dir / "control", run_dir / "output"
    control.mkdir(parents=True)
    env = dict(os.environ, CB_CONTROL_DIR=str(control), CB_OUTPUT_DIR=str(output), CB_SESSION_ID=f"run-{run_id}")
    env.pop("CB_REPLAY_DIR", None)

    session_s = args.duration
    if args.replay:
        env["CB_REPLAY_DIR"] = str(args.replay.resolve())
        length = recording_duration(args.replay)
        session_s = min(session_s, length) if session_s else length
    interactive = session_s is None

    if args.cmd:
        cmd = shlex.split(args.cmd, posix=not WINDOWS)
    else:
        cmd = ["cmd", "/c", str(REPO / "run.bat")] if WINDOWS else ["sh", str(REPO / "run.sh")]
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}

    print(f"[runner] {run_dir}\n[runner] starting: {' '.join(cmd)}")
    t_launch = time.time()
    proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdin=subprocess.DEVNULL, **flags)
    meter = Meter(proc.pid)
    meter.start()
    t_record = t_stop = t_exit = None
    timed_out = False
    try:
        if interactive:
            wait_or_enter("[runner] warm-up. Press Enter to press Record", None, proc)
        else:
            wait_or_enter("[runner] warm-up, Record", args.warmup, proc)
        if proc.poll() is not None:
            print(f"[runner] the pipeline exited during warm-up (exit code {proc.returncode}); see its output above")
            meter.stop()
            return 1
        t_record = time.time()
        (control / "session.start").write_text(f"{t_record:.3f}\n", encoding="utf-8")
        if interactive:
            wait_or_enter("[runner] RECORDING. Do your workflow, then press Enter to press Stop", None, proc)
        else:
            wait_or_enter("[runner] RECORDING, Stop", session_s, proc)
        if proc.poll() is not None:
            print(f"[runner] the pipeline exited before Stop (exit code {proc.returncode}); see its output above")
        t_stop = time.time()
        (control / "session.end").write_text(f"{t_stop:.3f}\n", encoding="utf-8")
        print("[runner] Stop. Waiting for the approval package ...")
        try:
            proc.wait(timeout=t_stop - t_record)
        except subprocess.TimeoutExpired:
            timed_out = True
            print("[runner] lag reached the session length: stopping the pipeline, as the final would")
            kill_tree(proc)
        t_exit = time.time()
    except KeyboardInterrupt:
        print("\n[runner] interrupted")
        kill_tree(proc)
        meter.stop()
        return 130
    finally:
        if proc.poll() is None:
            kill_tree(proc)
    meter.stop()

    session_len = t_stop - t_record
    lag = t_exit - t_stop
    ncpu = psutil.cpu_count() or 1
    cpu_session = (meter.cpu_seconds_at(t_stop) - meter.cpu_seconds_at(t_record)) / (session_len * ncpu)
    peak_rss = max((s[1] for s in meter.samples), default=0)
    metrics = {
        "run": run_id,
        "replay": str(args.replay) if args.replay else None,
        "session_s": round(session_len, 1),
        "lag_s": round(lag, 1),
        "lag_ratio": round(lag / session_len, 4),
        "stopped_by_runner": timed_out,
        "exit_code": proc.returncode,
        "peak_ram_mb": round(peak_rss / 1e6),
        "avg_cpu_pct_session": round(100 * cpu_session, 1),
        "cpu_cores": ncpu,
        "outbound_connections": sorted(meter.remote),
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    with open(run_dir / "profile.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t_since_record_s", "phase", "ram_mb", "cpu_pct_of_all_cores"])
        prev = None
        for t, rss, cpu in meter.samples:
            phase = "warmup" if t < t_record else "session" if t < t_stop else "after_stop"
            pct = 100 * (cpu - prev[2]) / ((t - prev[0]) * ncpu) if prev and t > prev[0] else 0.0
            w.writerow([round(t - t_record, 1), phase, round(rss / 1e6), round(pct, 1)])
            prev = (t, rss, cpu)

    print(f"""
[runner] ------------------------------------------------------------------
  session (Record -> Stop)   {session_len:7.1f} s    (warm-up was {t_record - t_launch:.0f} s)
  lag (Stop -> exit)         {lag:7.1f} s    = {lag / session_len:.3f} x session length{'  STOPPED BY RUNNER' if timed_out else ''}
  peak RAM, process tree     {peak_rss / 1e6:7.0f} MB
  avg CPU, Record -> Stop    {100 * cpu_session:7.1f} %    of all {ncpu} cores
  outbound connections       {', '.join(sorted(meter.remote)) or 'none seen'}
  exit code                  {proc.returncode}
  files                      {run_dir.relative_to(REPO)}/  (metrics.json, profile.csv, output/)
[runner] ------------------------------------------------------------------
""")
    result = output / "workflow.json"
    if not result.exists():
        print(f"[runner] no {result.relative_to(REPO)} written")
        return 1
    from companybrain.show import main as show

    private = args.private or (args.replay / "private_strings.txt" if args.replay else None)
    return show([str(result)] + (["--private", str(private)] if private and private.exists() else []))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
