# Company Brain Challenge: Privacy-First Workflow Capture

**Ki Reply challenge · On-device screen understanding & process knowledge graphs**

Much of a company's process knowledge is never written down: how to act on an email, which screens a
request passes through, which fields matter. Ki Reply's Company Brain captures this knowledge from
what happens on an employee's screen and turns it into a knowledge graph that people and AI agents
can query.

Screen data is hyper-personal. To pass the works council, capture and extraction must run **entirely
on the employee's laptop**, with local models only. Private content (a personal chat, online banking)
must never be stored, and the employee approves every piece of knowledge before it leaves the
laptop. And it all has to run **beside normal work, on older laptops** with limited RAM and CPU.

The product flow:

1. The employee presses **Record** and works as usual.
2. The laptop captures the screen and pre-processes what happened into workflow steps.
3. The employee presses **Stop** and gets an **approval package**: readable workflows with their steps.
4. The employee reviews and approves it; only then is it sent to the central knowledge graph.

This challenge is about steps 1 to 3: everything that happens on the laptop up to the approval package.

## Your task

Build the on-device part of this pipeline:

1. **Capture** the screen while a person works: decide how much and when (continuous, every few
   seconds, on change, on window switch, regions of interest).
2. **Extract** what the person did with local models only: OCR, small vision-language models, rules.
3. **Filter** out everything private before it is stored.
4. **Structure** the result as workflows (trigger → ordered steps → outcome) in `workflow.json`:
   the approval package the employee would review.

We load your `workflow.json` into Neo4j with the ingestion pipeline in this repo, so you can focus on
the hard trade-off: **capture quality vs. speed vs. RAM and CPU**.

**Clone this repo and build on it.** `pipeline/` is a working but deliberately naive baseline that
already follows the run contract: it waits for Record, takes a screenshot every 2 seconds, reads the URL
from the address bar with Tesseract, drops private frames by keyword, cuts steps on screen changes,
groups them into workflows and writes a valid `workflow.json` after Stop. Every stage is its own
module, so you can replace one at a time and measure what it changes.

## The workflows

Your pipeline should work for a whole **class of workflows**, not for one script:

- A **message** (email or Teams) asks the person to do something.
- The person does it in **one to three applications**, mostly in the browser, in about **5–10 steps**.
- The person **confirms or replies** at the end.
- In between, the person does **private things** (chat, banking, private mail) that must not show up
  in your output.

Two public examples to develop with (details in [docs/WORKFLOWS.md](docs/WORKFLOWS.md)):

- **Code review:** a GitHub notification email asks for a review. The person reads the pull request
  and the diff, comments, approves, merges, closes the issue, moves the card on the board, and replies.
- **Business trip booking:** a Teams message from the team lead asks for a trip. The person searches
  a train and a hotel, fills in traveler and cost center up to the checkout, and replies in Teams.

**During the hackathon** you perform and record these workflows yourself with our test accounts.
**In the final**, a Ki Reply team member performs two hidden workflows of the same class live on a
reference laptop while your pipeline runs: a variant of one example and one workflow you have not
seen, with private content you have not seen either.

## What we look at

| Criterion | What it means |
|---|---|
| Capture quality | Are the steps, screens, URLs, field values and entities right? Is each workflow linked to its trigger email and outcome? Can questions about the process be answered from the resulting graph? |
| Speed | How long after **Stop** until the approval package is ready? A person who records an 8-hour day cannot leave the laptop on for another 8 hours. |
| Resources | Peak RAM and CPU of your whole process tree while the person works. |
| Privacy | Anything from the private segments in your output costs points. |

## Rules

- Local, open-weight models only. No cloud APIs, no outbound network connections from your pipeline.
- Runs on the Windows reference laptop without GPU, started by one command ([run contract](docs/RUN_CONTRACT.md)).
- Inputs: screen pixels, active window title, process name, input activity as a capture trigger.
  Not allowed: browser DOM or extensions, the accessibility tree, logging typed keys.
- Output: text only. No screenshots, frames or base64 in `workflow.json`.
- Any language, framework or open-source tool, as long as it runs offline on the reference laptop.

## What is in this repo

```
README.md                    this task description
run.bat / run.sh             start command of your pipeline (the final calls run.bat)
install.bat                  one-time setup on the reference laptop
pipeline/                    the baseline pipeline: start here
  settings.py                all tuning knobs (interval, thresholds, private keywords, ...)
  sources.py                 live screen capture (mss) + active window; replay from a frames folder
  extract.py                 change detection, URL from the address bar, entities from text (OCR)
  privacy.py                 privacy filter (keyword blocklist)
  structure.py               observations -> steps -> workflows
  __main__.py                Record/Stop loop, writes workflow.json
docs/WORKFLOWS.md            the two workflows step by step, private segments, recording tips
docs/RUN_CONTRACT.md         how your pipeline is started, signalled and measured in the final
docs/GRAPH_MODEL.md          how workflow.json becomes a graph, example Cypher
schema/workflow.schema.json  the output format (JSON Schema)
examples/workflow.example.json  a hand-written example covering both workflows
companybrain/validate.py     check a workflow.json
companybrain/ingest.py       load workflow.json files into Neo4j
companybrain/search.py       search the graph (full-text, workflows, screens, entities, GraphRAG context)
mcp/                         query the graph from any MCP client via the Neo4j MCP server
neo4j/docker-compose.yml     local Neo4j
tools/session_signal.py      simulate the final's start/end signals
```

## Start building

```bash
git clone <this repo> && cd companybrain-capture-challenge
python -m venv .venv && source .venv/bin/activate       # Windows: install.bat does all of this
pip install -r requirements.txt -r pipeline/requirements.txt
# plus the Tesseract binary: Windows installer from UB Mannheim, brew install tesseract, apt install tesseract-ocr
```

Run the baseline live, exactly like in the final:

```bash
./run.sh                                  # Windows: run.bat  -> waits for Record
python tools/session_signal.py start      # second terminal: press "Record"
# ... perform a workflow from docs/WORKFLOWS.md ...
python tools/session_signal.py end        # press "Stop" -> output/workflow.json
```

Or iterate quickly on a recording of your own:

```bash
ffmpeg -i my-session.mp4 -vf fps=1 frames/%06d.png
python -m pipeline --replay frames --fps 1 --every 2 --session-id my-session
```

Then load the result and look at it (next section).

## Quickstart: Neo4j, ingestion, search

Requires Python 3.10+ and Neo4j 5 (Docker, Neo4j Desktop or a free AuraDB instance).

```bash
# 1. Neo4j
docker compose -f neo4j/docker-compose.yml up -d     # browser: http://localhost:7474, neo4j / companybrain

# 2. Python environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # adjust if your Neo4j runs elsewhere

# 3. Validate and load the example
python -m companybrain.validate examples/workflow.example.json
python -m companybrain.ingest examples/workflow.example.json

# 4. Search
python -m companybrain.search find "review request pull request"
python -m companybrain.search workflow "business trip"
python -m companybrain.search screens
python -m companybrain.search entity "#42"
python -m companybrain.search context "How do I book a business trip that my team lead asks for?"
```

Then replace the example with your own pipeline's output:

```bash
python -m companybrain.ingest output/workflow.json        # re-ingesting a session replaces it
python -m companybrain.ingest output/*.json --wipe        # start from an empty database
```

To query the graph from Claude, Cursor or another MCP client, see [mcp/README.md](mcp/README.md).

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

Times are seconds since **Record** was pressed. `description` should be one plain sentence the employee
could read and approve. `excluded_segments` holds time ranges only, never content. The full
definition is in [schema/workflow.schema.json](schema/workflow.schema.json), a complete example in
[examples/workflow.example.json](examples/workflow.example.json).

## Ideas to explore

| Lever | Options | Trade-off |
|---|---|---|
| Capture policy | fixed interval, frame difference, perceptual hash, window/URL change, input activity, regions of interest | more frames = better coverage, more CPU |
| Text extraction | Tesseract, PaddleOCR, RapidOCR (ONNX); full frame vs. cropped address bar, title bar, active form | cropping is faster and often more accurate |
| Screen understanding | small VLMs such as Florence-2, SmolVLM, Moondream, Qwen2.5-VL-3B (quantized), only on key frames | better descriptions, much more RAM |
| Privacy filter | allow-list of work apps and domains, text classifier, run it *before* expensive models | filtering early also saves compute |
| Structuring | rules (URL/title change = new step) vs. a small local LLM (1–4B, llama.cpp or Ollama) for descriptions and trigger linking | quality vs. RAM and lag |
| Scheduling | stream in real time vs. queue and batch during idle time, quantization, thread limits, unloading models | CPU while working vs. lag at the end |

**Stretch goal (not scored):** a simple approval view where the employee reviews, edits and approves the
package before it is sent.

Good luck, and have fun!
