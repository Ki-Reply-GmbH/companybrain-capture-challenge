# How your pipeline is run in the final

The final runs on identical older Windows laptops (no GPU; the exact model is announced at the
event). Your pipeline is started by our runner, a Ki Reply team member performs the hidden session,
and your pipeline has to deliver `workflow.json` shortly after the session ends.

The signals mirror the product: `session.start` is the employee pressing **Record**, `session.end`
is pressing **Stop**, and `workflow.json` is the **approval package** the employee would review.

## What you hand in

A folder (or a Git repo) that we copy to the reference laptop, containing:

- `run.bat` (or `run.ps1`): **one** command that starts your whole pipeline, including any model server.
  The `run.bat` in this repo starts the baseline; point it at your own pipeline.
- Everything it needs offline: models, binaries, Python environment or an installer script that we
  run before your slot (`install.bat` / `install.ps1`, may use the network).
- `README.md`: your configuration in a few lines (capture policy, models, scheduling).

## The sequence

1. **Start.** The runner sets two environment variables and launches your start command:
   - `CB_CONTROL_DIR`: folder where the runner puts signal files.
   - `CB_OUTPUT_DIR`: folder where you write `workflow.json`.
   You get up to **60 seconds** to load models.
2. **Record.** The runner creates the file `CB_CONTROL_DIR/session.start` when the performer
   begins. All timestamps in your output (`t_start`, `t_end`, `t`) are seconds since this moment.
3. **The session.** The performer works for about 20 minutes. Your pipeline captures and processes
   whatever and whenever it wants.
4. **Stop.** The runner creates `CB_CONTROL_DIR/session.end`. From now on the clock for the
   processing lag runs.
5. **Approval package.** Your pipeline finishes processing, writes `CB_OUTPUT_DIR/workflow.json`, and exits
   with code 0. The lag is the time from `session.end` to your exit. If the lag reaches the session
   length, the run is stopped.

Peak RAM and CPU are measured for your whole process tree (including child processes such as a
model server) from start to exit.

## Testing it yourself

Simulate the runner with the helper in this repo:

```bat
set CB_CONTROL_DIR=%CD%\control
set CB_OUTPUT_DIR=%CD%\output
start "" run.bat
python tools\session_signal.py start
rem ... work on the laptop ...
python tools\session_signal.py end
```

Then check and load the result:

```bat
python -m companybrain.validate output\workflow.json
python -m companybrain.ingest output\workflow.json
```

## Allowed inputs

| Allowed | Not allowed |
|---|---|
| Screen pixels (any capture API: Windows Graphics Capture, DXGI, `mss`, ...) | Browser DOM, browser extensions, DevTools protocol |
| Active window title and process name | Accessibility / UI Automation tree |
| That input happened (a click or key press, as a capture trigger) | Logging which keys were typed |
| Local models and files you bring | Any outbound network connection from your pipeline |

The idea: extraction has to work from what is visible on screen, like it would for a custom
frontend or a remote desktop session where no DOM or accessibility data exists.
