"""Look at a workflow.json the way the employee (and later the graph) will see it. No Neo4j needed.

Usage:
    python -m companybrain.show output/workflow.json
    python -m companybrain.show output/workflow.json --private recordings/sample/private_strings.txt

Prints: validation result, the approval package (workflows, triggers, steps), a preview of the graph
the ingestion would build from it (screens and entities shared across steps), the gaps a Q&A agent
would trip over, and optionally whether any private test strings leaked into the file.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from .graph_model import to_rows
from .validate import load_and_validate


def _mmss(t: float | None) -> str:
    if t is None:
        return "?"
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def _short_url(url: str | None) -> str:
    return (url or "").removeprefix("https://").removeprefix("http://")


def package(doc: dict) -> list[str]:
    wfs = doc["workflows"]
    excluded = doc["excluded_segments"]
    out = [
        f"Session {doc['session_id']} · {_mmss(doc.get('duration_s'))} · {len(wfs)} workflows · "
        f"{sum(len(w['steps']) for w in wfs)} steps · {len(excluded)} private segments "
        f"({_mmss(sum(s['t_end'] - s['t_start'] for s in excluded))} excluded)",
    ]
    for wi, wf in enumerate(wfs, start=1):
        out += ["", f"{wi}  {wf['name']}"]
        trig = wf.get("trigger")
        if trig:
            out.append(f"   trigger  {trig['type']} at {_mmss(trig.get('t'))} · from: {trig.get('from', '-')} · "
                       f"subject: {trig.get('subject', '-')}")
            out.append(f"            request: {trig.get('request', '-')}")
        else:
            out.append("   trigger  -")
        for st in sorted(wf["steps"], key=lambda s: s["order"]):
            out.append(f"   {st['order']:>2}  {_mmss(st['t_start'])}-{_mmss(st['t_end'])}  "
                       f"{st['application']} · {st['screen']} · {st['action']}")
            pad = " " * 18
            if st.get("url"):
                out.append(pad + _short_url(st["url"]))
            out.append(pad + st["description"])
            for f in st.get("fields", []):
                out.append(pad + f"field  {f['label']} = {f.get('value', '')}")
            if st.get("entities"):
                out.append(pad + "entities  " + ", ".join(f"{e['type']} {e['value']}" for e in st["entities"]))
        out.append(f"   outcome  {wf.get('outcome', '-')}")
    if excluded:
        out += ["", "excluded  " + " · ".join(f"{_mmss(s['t_start'])}-{_mmss(s['t_end'])} {s.get('reason', '')}"
                                            for s in excluded)]
    return out


def graph_preview(doc: dict) -> list[str]:
    rows = to_rows(doc)
    steps_per_screen = Counter(s["screen_key"] for s in rows["steps"])
    steps_per_entity = Counter(e["key"] for e in rows["entities"])
    entity_label = {e["key"]: f"{e['type']} {e['value']}" for e in rows["entities"]}
    apps = sorted({s["application"] for s in rows["screens"]})
    shared_screens = [(k, n) for k, n in steps_per_screen.most_common() if n > 1]
    shared_entities = [(k, n) for k, n in steps_per_entity.most_common() if n > 1]
    out = [
        "",
        "Graph preview (what the ingestion builds from this file)",
        f"  applications  {len(apps)}: {', '.join(apps)}",
        f"  screens       {len(rows['screens'])}, {len(shared_screens)} of them reached by more than one step",
    ]
    for key, n in shared_screens[:6]:
        out.append(f"                  {key.split('|', 1)[1]}  ({n} steps)")
    out.append(f"  entities      {len(steps_per_entity)}, {len(shared_entities)} of them link more than one step"
               + (": " + ", ".join(f"{entity_label[k]} ({n})" for k, n in shared_entities[:6]) if shared_entities else ""))
    out.append(f"  fields        {len({f['key'] for f in rows['fields']})}")
    return out


def gaps(doc: dict) -> list[str]:
    wfs = doc["workflows"]
    steps = [s for w in wfs for s in w["steps"]]
    trig = [w["trigger"] for w in wfs if w.get("trigger")]
    checks = [
        (sum(1 for w in wfs if not w.get("trigger")), len(wfs), "workflows have no trigger"),
        (sum(1 for t in trig if not t.get("from")), len(trig), "triggers have no sender ('from')"),
        (sum(1 for t in trig if not t.get("request")), len(trig), "triggers have no 'request'"),
        (sum(1 for w in wfs if not w.get("outcome")), len(wfs), "workflows have no 'outcome'"),
        (sum(1 for s in steps if not s.get("fields")), len(steps), "steps have no 'fields'"),
        (sum(1 for s in steps if not s.get("url")), len(steps), "steps have no 'url' (fine for desktop apps)"),
    ]
    lines = [f"  - {n} of {total} {text}" for n, total, text in checks if n]
    return (["", "Gaps the Q&A agent will notice"] + lines) if lines else []


def privacy(doc: dict, path: Path) -> list[str]:
    needles = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    text = json.dumps(doc, ensure_ascii=False).lower()
    leaks = [(n, text.count(n.lower())) for n in needles if n.lower() in text]
    if not leaks:
        return ["", f"Privacy  {len(needles)} private strings checked, none found"]
    return ["", f"Privacy  LEAKED {len(leaks)} of {len(needles)} private strings:"] + \
           [f"  - {n!r} ({c}x)" for n, c in leaks]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path, nargs="?", default=Path("output/workflow.json"))
    parser.add_argument("--private", type=Path, help="text file with private strings (one per line) that must not appear")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # window titles can hold characters a Windows console cannot print
        sys.stdout.reconfigure(errors="replace")

    doc, problems = load_and_validate(args.file)
    if problems:
        print(f"INVALID  {args.file}")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"OK  {args.file}\n")
    lines = package(doc) + graph_preview(doc) + gaps(doc)
    if args.private:
        lines += privacy(doc, args.private)
    print("\n".join(lines))
    return 2 if any("LEAKED" in ln for ln in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
