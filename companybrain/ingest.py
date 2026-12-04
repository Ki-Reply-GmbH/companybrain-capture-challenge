"""Load one or more workflow.json files into Neo4j.

Usage:
    python -m companybrain.ingest output/workflow.json
    python -m companybrain.ingest examples/workflow.example.json --wipe   # empty the database first
    python -m companybrain.ingest a.json b.json --prune                   # drop shared nodes nobody uses anymore

Re-ingesting a session replaces its workflows, triggers and steps. Shared nodes
(Application, Screen, Field, Entity) are merged by key and kept.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import get_driver
from .graph_model import to_rows
from .validate import load_and_validate

SETUP = [
    "CREATE CONSTRAINT session_id IF NOT EXISTS FOR (n:Session) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT workflow_id IF NOT EXISTS FOR (n:Workflow) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT trigger_id IF NOT EXISTS FOR (n:Trigger) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT step_id IF NOT EXISTS FOR (n:Step) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT application_name IF NOT EXISTS FOR (n:Application) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT screen_key IF NOT EXISTS FOR (n:Screen) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT field_key IF NOT EXISTS FOR (n:Field) REQUIRE n.key IS UNIQUE",
    "CREATE CONSTRAINT entity_key IF NOT EXISTS FOR (n:Entity) REQUIRE n.key IS UNIQUE",
    """
    CREATE FULLTEXT INDEX knowledge_text IF NOT EXISTS
    FOR (n:Workflow|Trigger|Step|Screen|Entity)
    ON EACH [n.name, n.outcome, n.request, n.subject, n.description, n.screen_name, n.window_title, n.url, n.value]
    """,
]

DELETE_SESSION = """
MATCH (s:Session {id: $session_id})<-[:IN_SESSION]-(w:Workflow)
OPTIONAL MATCH (w)-[:HAS_STEP]->(st:Step)
OPTIONAL MATCH (w)-[:TRIGGERED_BY]->(t:Trigger)
WITH collect(DISTINCT w) + collect(DISTINCT st) + collect(DISTINCT t) AS nodes
UNWIND nodes AS n
DETACH DELETE n
"""

LOAD_SESSION = """
MERGE (s:Session {id: $row.id})
SET s.started_at = $row.started_at,
    s.duration_s = $row.duration_s,
    s.excluded_segments = $row.excluded_segments,
    s.excluded_seconds = $row.excluded_seconds,
    s.ingested_at = datetime()
"""

LOAD_WORKFLOWS = """
UNWIND $rows AS r
MATCH (s:Session {id: r.session_id})
MERGE (w:Workflow {id: r.id})
SET w.name = r.name, w.outcome = r.outcome, w.session_id = r.session_id
MERGE (w)-[:IN_SESSION]->(s)
"""

LOAD_TRIGGERS = """
UNWIND $rows AS r
MATCH (w:Workflow {id: r.workflow_id})
MERGE (t:Trigger {id: r.id})
SET t.type = r.type, t.sender = r.sender, t.subject = r.subject, t.request = r.request, t.t = r.t
MERGE (w)-[:TRIGGERED_BY]->(t)
"""

LOAD_SCREENS = """
UNWIND $rows AS r
MERGE (a:Application {name: r.application})
MERGE (sc:Screen {key: r.key})
  ON CREATE SET sc.name = r.name, sc.url_pattern = r.url_pattern
MERGE (sc)-[:OF_APPLICATION]->(a)
"""

LOAD_STEPS = """
UNWIND $rows AS r
MATCH (w:Workflow {id: r.workflow_id})
MATCH (sc:Screen {key: r.screen_key})
MERGE (st:Step {id: r.id})
SET st += r.props
MERGE (w)-[hs:HAS_STEP]->(st)
SET hs.order = r.order
MERGE (st)-[:ON_SCREEN]->(sc)
"""

LOAD_NEXT = """
UNWIND $rows AS r
MATCH (a:Step {id: r.from_id})
MATCH (b:Step {id: r.to_id})
MERGE (a)-[:NEXT]->(b)
"""

LOAD_FIELDS = """
UNWIND $rows AS r
MATCH (st:Step {id: r.step_id})
MATCH (sc:Screen {key: r.screen_key})
MERGE (f:Field {key: r.key})
  ON CREATE SET f.label = r.label
MERGE (sc)-[:HAS_FIELD]->(f)
MERGE (st)-[fl:FILLED]->(f)
SET fl.value = r.value
"""

LOAD_ENTITIES = """
UNWIND $rows AS r
MATCH (st:Step {id: r.step_id})
MERGE (e:Entity {key: r.key})
  ON CREATE SET e.type = r.type, e.value = r.value
MERGE (st)-[:REFERENCES]->(e)
"""

PRUNE = [
    "MATCH (f:Field) WHERE NOT (f)<-[:FILLED]-() DETACH DELETE f",
    "MATCH (e:Entity) WHERE NOT (e)<-[:REFERENCES]-() DETACH DELETE e",
    "MATCH (sc:Screen) WHERE NOT (sc)<-[:ON_SCREEN]-() DETACH DELETE sc",
    "MATCH (a:Application) WHERE NOT (a)<-[:OF_APPLICATION]-() DETACH DELETE a",
    "MATCH (s:Session) WHERE NOT (s)<-[:IN_SESSION]-() DETACH DELETE s",
]


def _load_document(tx, rows: dict) -> None:
    tx.run(DELETE_SESSION, session_id=rows["session"]["id"]).consume()
    tx.run(LOAD_SESSION, row=rows["session"]).consume()
    for query, key in (
        (LOAD_WORKFLOWS, "workflows"),
        (LOAD_TRIGGERS, "triggers"),
        (LOAD_SCREENS, "screens"),
        (LOAD_STEPS, "steps"),
        (LOAD_NEXT, "next"),
        (LOAD_FIELDS, "fields"),
        (LOAD_ENTITIES, "entities"),
    ):
        if rows[key]:
            tx.run(query, rows=rows[key]).consume()


def ingest(paths: list[Path], wipe: bool = False, prune: bool = False) -> int:
    documents = []
    for path in paths:
        doc, problems = load_and_validate(path)
        if problems:
            print(f"INVALID  {path}", file=sys.stderr)
            for p in problems:
                print(f"  - {p}", file=sys.stderr)
            return 1
        documents.append((path, doc))

    driver, database = get_driver()
    with driver:
        driver.verify_connectivity()
        with driver.session(database=database) as session:
            if wipe:
                session.run("MATCH (n) DETACH DELETE n").consume()
            for statement in SETUP:
                session.run(statement).consume()
            for path, doc in documents:
                rows = to_rows(doc)
                session.execute_write(_load_document, rows)
                print(
                    f"LOADED   {path}  session={rows['session']['id']}  "
                    f"workflows={len(rows['workflows'])} steps={len(rows['steps'])} "
                    f"screens={len(rows['screens'])} entities={len(rows['entities'])}"
                )
            if prune:
                for statement in PRUNE:
                    session.run(statement).consume()
                print("PRUNED   unused shared nodes")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path, help="workflow.json files")
    parser.add_argument("--wipe", action="store_true", help="delete everything in the database first")
    parser.add_argument("--prune", action="store_true", help="remove shared nodes no step uses anymore")
    args = parser.parse_args(argv)
    return ingest(args.files, wipe=args.wipe, prune=args.prune)


if __name__ == "__main__":
    sys.exit(main())
