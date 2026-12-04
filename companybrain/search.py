"""Search the workflow graph from the command line.

Usage:
    python -m companybrain.search find "review request pull request"   # full-text hits with workflow context
    python -m companybrain.search workflow "business trip"             # a workflow step by step
    python -m companybrain.search screens                              # all screens and how often they are used
    python -m companybrain.search entity "#42"                         # where an entity appears
    python -m companybrain.search context "How do I book a trip?"      # text context for an LLM (GraphRAG)

Add --json to any command for machine-readable output.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from .config import get_driver

_LUCENE_SPECIAL = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')

FIND = """
CALL db.index.fulltext.queryNodes('knowledge_text', $query) YIELD node, score
WITH node, score ORDER BY score DESC LIMIT $limit
OPTIONAL MATCH (via_step:Workflow)-[:HAS_STEP]->(node)
OPTIONAL MATCH (via_trigger:Workflow)-[:TRIGGERED_BY]->(node)
OPTIONAL MATCH (via_screen:Workflow)-[:HAS_STEP]->(:Step)-[:ON_SCREEN]->(node)
OPTIONAL MATCH (via_entity:Workflow)-[:HAS_STEP]->(:Step)-[:REFERENCES]->(node)
WITH node, score,
     coalesce(via_step, via_trigger, CASE WHEN node:Workflow THEN node END) AS direct,
     collect(DISTINCT via_screen.id) + collect(DISTINCT via_entity.id) AS related_ids
RETURN labels(node)[0] AS kind,
       score,
       coalesce(node.name, node.description, node.request, node.value) AS text,
       node.order AS step_order,
       direct.id AS workflow_id,
       direct.name AS workflow_name,
       related_ids[..5] AS related_workflow_ids
ORDER BY score DESC
"""

FIND_WORKFLOWS = """
MATCH (w:Workflow)
WHERE w.id = $query OR toLower(w.name) CONTAINS toLower($query)
OPTIONAL MATCH (w)-[:TRIGGERED_BY]->(t:Trigger)
RETURN w {.id, .name, .outcome, .session_id} AS workflow,
       t {.type, .sender, .subject, .request} AS trig
ORDER BY w.id
LIMIT $limit
"""

WORKFLOW_STEPS = """
MATCH (w:Workflow {id: $workflow_id})-[:HAS_STEP]->(st:Step)-[:ON_SCREEN]->(sc:Screen)-[:OF_APPLICATION]->(a:Application)
OPTIONAL MATCH (st)-[fl:FILLED]->(f:Field)
WITH st, sc, a, collect(CASE WHEN f IS NULL THEN NULL ELSE {label: f.label, value: fl.value} END) AS fields
OPTIONAL MATCH (st)-[:REFERENCES]->(e:Entity)
RETURN st.order AS step_order, a.name AS application, sc.name AS screen, sc.url_pattern AS url_pattern,
       st.url AS url, st.action AS action, st.description AS description,
       fields, collect(e {.type, .value}) AS entities
ORDER BY step_order
"""

SCREENS = """
MATCH (sc:Screen)-[:OF_APPLICATION]->(a:Application)
OPTIONAL MATCH (st:Step)-[:ON_SCREEN]->(sc)
OPTIONAL MATCH (w:Workflow)-[:HAS_STEP]->(st)
OPTIONAL MATCH (sc)-[:HAS_FIELD]->(f:Field)
RETURN a.name AS application, sc.name AS screen, sc.url_pattern AS url_pattern,
       count(DISTINCT st) AS steps, count(DISTINCT w) AS workflows,
       collect(DISTINCT f.label)[..8] AS fields
ORDER BY application, steps DESC
"""

ENTITY = """
MATCH (e:Entity)
WHERE toLower(e.value) CONTAINS toLower($query)
MATCH (w:Workflow)-[:HAS_STEP]->(st:Step)-[:REFERENCES]->(e)
RETURN e.type AS type, e.value AS value, w.id AS workflow_id, w.name AS workflow,
       st.order AS step, st.description AS description
ORDER BY workflow_id, step
LIMIT $limit
"""


def escape_lucene(text: str) -> str:
    """Escape Lucene query syntax so free text can be passed to the full-text index."""
    return _LUCENE_SPECIAL.sub(r"\\\1", text)


def _records(session, cypher: str, **params) -> list[dict]:
    return [record.data() for record in session.run(cypher, params)]


def find(session, text: str, limit: int = 10) -> list[dict]:
    return _records(session, FIND, query=escape_lucene(text), limit=limit)


def workflows(session, text: str, limit: int = 5) -> list[dict]:
    result = []
    for row in _records(session, FIND_WORKFLOWS, query=text, limit=limit):
        wf = row["workflow"]
        wf["trigger"] = row["trig"]
        wf["steps"] = _records(session, WORKFLOW_STEPS, workflow_id=wf["id"])
        result.append(wf)
    return result


def screens(session) -> list[dict]:
    return _records(session, SCREENS)


def entity(session, text: str, limit: int = 50) -> list[dict]:
    return _records(session, ENTITY, query=text, limit=limit)


def context(session, question: str, max_workflows: int = 3) -> dict:
    """GraphRAG-style retrieval: full-text hits -> the workflows they belong to -> full step lists."""
    hits = find(session, question, limit=20)
    ordered_ids: list[str] = []
    for hit in hits:
        for wf_id in [hit.get("workflow_id"), *(hit.get("related_workflow_ids") or [])]:
            if wf_id and wf_id not in ordered_ids:
                ordered_ids.append(wf_id)
    selected = []
    for wf_id in ordered_ids[:max_workflows]:
        selected.extend(workflows(session, wf_id, limit=1))
    return {"question": question, "hits": hits, "workflows": selected}


# ---------------------------------------------------------------- formatting

def format_workflow(wf: dict) -> str:
    lines = [f"Workflow {wf['id']}: {wf['name']}"]
    trig = wf.get("trigger")
    if trig:
        lines.append(f"  Trigger ({trig.get('type')}): from {trig.get('sender')} | {trig.get('subject')}")
        if trig.get("request"):
            lines.append(f"    Request: {trig['request']}")
    for st in wf.get("steps", []):
        lines.append(f"  {st['step_order']:>2}. [{st['application']}] {st['screen']} - {st['action']}: {st['description']}")
        if st.get("url_pattern"):
            lines.append(f"      screen: {st['url_pattern']}")
        for f in st.get("fields") or []:
            lines.append(f"      field  {f['label']} = {f.get('value')}")
        for e in st.get("entities") or []:
            lines.append(f"      entity {e['type']}: {e['value']}")
    if wf.get("outcome"):
        lines.append(f"  Outcome: {wf['outcome']}")
    return "\n".join(lines)


def _print(rows, as_json: bool, formatter) -> None:
    if as_json:
        print(json.dumps(rows, indent=2, ensure_ascii=False, default=str))
    else:
        print(formatter(rows))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("find", help="full-text search over workflows, triggers, steps, screens and entities")
    p.add_argument("text")
    p.add_argument("--limit", type=int, default=10)
    p = sub.add_parser("workflow", help="show workflows by id or name substring")
    p.add_argument("text")
    sub.add_parser("screens", help="list known screens")
    p = sub.add_parser("entity", help="where does an entity value appear")
    p.add_argument("text")
    p = sub.add_parser("context", help="retrieval context for a question (GraphRAG)")
    p.add_argument("question")
    p.add_argument("--max-workflows", type=int, default=3)
    args = parser.parse_args(argv)

    driver, database = get_driver()
    with driver, driver.session(database=database, default_access_mode="READ") as session:
        if args.command == "find":
            _print(find(session, args.text, args.limit), args.json, lambda rows: "\n".join(
                f"{r['score']:.2f}  {r['kind']:<9} {r['text']}"
                + (f"   <- {r['workflow_name']} (step {r['step_order']})" if r.get("workflow_name") and r.get("step_order")
                   else f"   <- {r['workflow_name']}" if r.get("workflow_name") else "")
                + (f"   used in {', '.join(r['related_workflow_ids'])}" if r.get("related_workflow_ids") else "")
                for r in rows) or "no hits")
        elif args.command == "workflow":
            _print(workflows(session, args.text), args.json,
                   lambda rows: "\n\n".join(format_workflow(w) for w in rows) or "no workflow found")
        elif args.command == "screens":
            _print(screens(session), args.json, lambda rows: "\n".join(
                f"{r['application']:<15} {r['screen']:<40} steps={r['steps']:<3} workflows={r['workflows']:<3} {r['url_pattern'] or ''}"
                for r in rows) or "no screens")
        elif args.command == "entity":
            _print(entity(session, args.text), args.json, lambda rows: "\n".join(
                f"{r['type']}: {r['value']}  ->  {r['workflow']} step {r['step']}: {r['description']}"
                for r in rows) or "entity not found")
        elif args.command == "context":
            _print(context(session, args.question, args.max_workflows), args.json,
                   lambda ctx: "\n\n".join(format_workflow(w) for w in ctx["workflows"]) or "no relevant workflows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
