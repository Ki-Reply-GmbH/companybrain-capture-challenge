# Company Brain Challenge: Privacy-First Workflow Capture

**Ki Reply challenge · On-device screen understanding with local models**

Much of a company's process knowledge is never written down: how to act on an email, which screens a
request passes through, which fields matter. Ki Reply's Company Brain captures this knowledge from what
happens on an employee's screen and turns it into a knowledge graph that people and AI agents can query.

Screen data is hyper-personal. So capture and extraction run **entirely on the employee's laptop with
local models**, private content (a personal chat, online banking) is dropped before anything is stored,
and it all has to run **beside normal work on an older laptop**, CPU only, with little RAM to spare.

## Your task

The employee presses **Record**, works as usual and presses **Stop**. Build what happens on the laptop
in between: capture the screen, understand it with local models, drop everything private, and write
an **approval package** (`workflow.json`: trigger → ordered steps → outcome) shortly after Stop.

That's the whole job. We load your `workflow.json` into the knowledge graph ourselves, so **you do not
need Neo4j**. Spend your time on the hard trade-off: **extraction quality vs. speed vs. RAM and CPU**.

## Get going in 5 minutes

Needs Python 3.11+ and nothing else: no Tesseract, no Docker, no model server.

```bash
git clone <this repo> && cd companybrain-capture-challenge
install.bat                     # macOS / Linux: ./install.sh
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate

python -m pipeline --replay recordings/sample
python -m companybrain.show output/workflow.json --private recordings/sample/private_strings.txt
```

`install` sets up a virtualenv and generates `recordings/sample/`, a synthetic 9-minute session: a code
review requested by email, a trip booking requested in Teams, and a private WhatsApp chat and online
banking in between. The baseline replays it in about ten seconds and `show` prints the resulting approval
package, a preview of the graph it would become, and whether any private strings leaked.

What the baseline gets right on the sample: both workflows and their steps, all URLs, PR and issue numbers,
dates, the cost center, and both private segments are left out without a trace. What it gets wrong is
your starting point:

- triggers have no sender and no request, workflows have no outcome
- the Teams reply after the banking break becomes a third workflow
- screen names are window titles, descriptions are templates, unknown sites are host names (`travel.example.test`)
- no form fields (traveler, cost center, review comment) and generic entity types (`number_ref`)
- the sample is drawn, not recorded: real screens are much harder. Record your own (below).

## The development loop

| Step | Command | What for |
|---|---|---|
| 1. Record a session | `python tools/record.py recordings/review-01` (Ctrl+C stops) | Perform a workflow from [docs/WORKFLOWS.md](docs/WORKFLOWS.md) with our test accounts. Saves frames + window title + process name. |
| 2. Iterate on quality | `python -m pipeline --replay recordings/review-01`<br>`python -m companybrain.show` | As fast as your laptop allows. Change a stage, replay, compare. |
| 3. Measure like the final | `python tools/runner.py --replay recordings/review-01` | Plays the recording in real time and measures your whole process tree: peak RAM, average CPU, time from Stop to `workflow.json`, network connections. Writes `runs/<time>/profile.csv` for your resource chart. |
| 4. Go live | `python tools/runner.py` | Same, but on the real screen: Enter = Record, Enter = Stop. Do this at least once on Windows; the final is live, not a replay. |

Developing on macOS or Linux works fine. On macOS, allow *Screen Recording* for your terminal
(System Settings → Privacy & Security), otherwise screenshots only show the wallpaper, and allow it to
control *System Events* for window titles. On Linux, install `xdotool` for window titles.

## Where to plug in your models

`pipeline/` is a working but deliberately naive baseline. Every stage is its own module and every knob
sits in [`pipeline/settings.py`](pipeline/settings.py): replace one stage at a time and measure what it changes.

| Stage | Where | Baseline | Your move |
|---|---|---|---|
| Capture | `sources.py`, `run_live()` in `__main__.py` | full screenshot every 2 s | event-driven (window/URL change, input activity), adaptive rate, regions of interest |
| Every frame (keep it cheap) | `observe()` in `extract.py` | change hash; OCR of the top bar when the screen changed | tighter crops, skip OCR on unchanged screens, smaller inputs |
| Once per step (key frame) | `key_frame()` in `extract.py` | full-frame OCR → regex entities; optional VLM | field/value extraction, trigger sender and request, screen names |
| OCR | `ocr.py` | RapidOCR (ONNX, pip) | Tesseract, other ONNX models; RAM vs. accuracy |
| Vision-language model | `vlm.py` | off; llama.cpp + any GGUF VLM | which model, which frames, when to run it |
| Privacy | `privacy.py` | keyword blocklist on title and address bar | allow-list of work apps, text classifier, run it before anything expensive |
| Structuring | `structure.py` | rules: URL/title change = new step, message app = trigger | better workflow splitting, a small local LLM for names, requests, outcomes |

A local vision-language model is two commands away (llama.cpp CPU build + SmolVLM-256M, about 300 MB).
The 256M model is there to check the wiring and the timing; its answers are mostly wrong. Finding a model
and a schedule that are good enough *and* fit the budget is the challenge:

```bash
python tools/fetch_model.py smolvlm-256m        # see --list for bigger models
python -m pipeline --replay recordings/sample --vlm smolvlm-256m
```

[docs/MODELS.md](docs/MODELS.md) has what we measured, the RAM pitfalls, other runtimes and how to ship
models offline. Any language, framework or model is fine as long as it follows the [rules](#rules); the
Python baseline is just a head start.

## The final

Before your slot we copy your repo to an older Windows laptop without GPU and run `install.bat` (may use
the network). Then the runner starts `run.bat` (no network from here on) and gives it up to 60 s to load
models. A Ki Reply team member presses Record, performs **two hidden workflows of the same class** (a
variant of one example and one you have not seen) with private content you have not seen either, about
20 minutes in total, and presses Stop. Your pipeline writes `workflow.json` and exits.
`tools/runner.py` does the same on your laptop. Details: [docs/RUN_CONTRACT.md](docs/RUN_CONTRACT.md).

**Hand in:** `run.bat` (one command that starts everything, including any model server), `install.bat`
(fetches everything it needs, including models), and a few lines in this README about your configuration:
capture policy, models, scheduling. Plus a 3-minute pitch of the trade-off you chose.

## What we look at

| Criterion | What it means |
|---|---|
| Capture quality | Are the steps, screens, URLs, field values and entities right? Is each workflow linked to its trigger message and outcome? Can questions about the process be answered from the resulting graph? |
| Speed | How long after **Stop** until the approval package is ready? A person who records an 8-hour day cannot leave the laptop on for another 8 hours. |
| Resources | Peak RAM and average CPU of your whole process tree while the person works. |
| Privacy | Anything from the private segments in your output costs points. |

## Rules

- Local, open-weight models only (max. 20 GB on disk). No cloud APIs, no outbound network connections at run time.
- Runs on the Windows reference laptop without GPU, started by one command.
- Inputs: screen pixels, active window title, process name, input activity as a capture trigger.
  Not allowed: browser DOM or extensions, the accessibility tree, logging typed keys.
- Output: text only. No screenshots, frames or base64 in `workflow.json`.
- Any language, framework or open-source tool, as long as it runs offline on the reference laptop.

## Output format in short

```json
{
  "schema_version": "1.0",
  "session_id": "team07-run3",
  "workflows": [{
    "name": "Review and merge a pull request requested by email",
    "trigger": {"type": "email", "from": "notifications@github.com", "subject": "...", "request": "Review PR #42", "t": 8.0},
    "steps": [{
      "order": 3, "t_start": 74.0, "t_end": 212.0,
      "application": "GitHub", "window_title": "...",
      "url": "https://github.com/<org>/<repo>/pull/42/files",
      "screen": "Pull request - files changed", "action": "comment",
      "description": "Reads the diff and adds two review comments",
      "fields": [{"label": "Review comment", "value": "..."}],
      "entities": [{"type": "pull_request", "value": "#42"}]
    }],
    "outcome": "PR #42 merged, issue #37 closed"
  }],
  "excluded_segments": [{"t_start": 340.0, "t_end": 398.0, "reason": "private"}]
}
```

Times are seconds since Record. `description` is one plain sentence the employee could approve.
`excluded_segments` holds time ranges only, never content. Full definition:
[schema/workflow.schema.json](schema/workflow.schema.json); a complete hand-written example:
[examples/workflow.example.json](examples/workflow.example.json) (try `python -m companybrain.show examples/workflow.example.json`).

What makes the graph good, without touching it: a correct, complete `url` and a consistent `application`
name on every step (screens are merged across workflows by URL pattern), entity values written the same way
everywhere, and filled-in `trigger.from`, `trigger.request` and `outcome`. `show` points out what is missing.

## The graph (optional)

After the final we load your `workflow.json` into Neo4j and a fixed Q&A agent asks it questions through
the Neo4j MCP server. You can run the same setup locally to try your own questions for the pitch demo:
Neo4j in Docker, the ingestion, a search CLI and the MCP config are in [graph/](graph/README.md).

## What is in this repo

```
install.bat / install.sh     one-time setup: virtualenv, pip packages, sample session
run.bat / run.sh             start command of your pipeline (the final calls run.bat)
pipeline/                    the baseline: start here
  settings.py                all knobs (capture interval, OCR, VLM, privacy keywords, ...)
  sources.py                 live screen (mss) + active window; replay of recordings
  extract.py                 per frame: change detection, URL; per step: entities, VLM
  ocr.py                     OCR engines (RapidOCR, Tesseract) behind one interface
  vlm.py                     optional local VLM via llama.cpp
  privacy.py                 privacy filter
  structure.py               observations -> steps -> workflows
  __main__.py                Record/Stop loop, writes workflow.json
tools/
  runner.py                  run and measure your pipeline like the final
  record.py                  record a dev session (frames + window titles) for replay
  fetch_model.py             download llama.cpp and a small VLM for offline use
  make_sample.py             generate the synthetic sample session
  session_signal.py          send Record/Stop by hand
companybrain/                validate.py, show.py (no Neo4j needed); ingest.py, search.py (graph/)
docs/WORKFLOWS.md            the two example workflows step by step, private segments, recording tips
docs/RUN_CONTRACT.md         how your pipeline is started, signalled and measured in the final
docs/MODELS.md               local models: what we measured, pitfalls, runtimes
schema/, examples/           output schema and a hand-written example
graph/                       optional: Neo4j, ingestion, search, MCP
```

Good luck, and have fun!
