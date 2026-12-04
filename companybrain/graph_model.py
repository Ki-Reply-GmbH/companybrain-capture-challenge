"""Turn a validated workflow.json into row batches for the Neo4j graph model.

Graph model (see docs/GRAPH_MODEL.md):

    (:Session)<-[:IN_SESSION]-(:Workflow)-[:TRIGGERED_BY]->(:Trigger)
    (:Workflow)-[:HAS_STEP {order}]->(:Step)-[:NEXT]->(:Step)
    (:Step)-[:ON_SCREEN]->(:Screen)-[:OF_APPLICATION]->(:Application)
    (:Screen)-[:HAS_FIELD]->(:Field)<-[:FILLED {value}]-(:Step)
    (:Step)-[:REFERENCES]->(:Entity)

Session-specific nodes (Workflow, Trigger, Step) get ids derived from the session id.
Shared nodes (Application, Screen, Field, Entity) are merged by a normalized key, so the
same screen seen in different sessions or workflows becomes one node. That is where
process knowledge accumulates.

This module has no Neo4j dependency, so it can be tested and reused on its own.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_HEXISH = re.compile(r"^[0-9a-f]{7,}$", re.I)
_HAS_DIGIT_RUN = re.compile(r"\d{3,}")


def _norm_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).lower()


def _is_id_segment(segment: str) -> bool:
    return (
        segment.isdigit()
        or bool(_UUID.match(segment))
        or bool(_HEXISH.match(segment) and any(c.isdigit() for c in segment))
        or bool(_HAS_DIGIT_RUN.search(segment) and len(segment) > 12)
    )


def url_pattern(url: str | None) -> str | None:
    """Reduce a URL to a screen pattern: host + path, ids replaced by {id}, no query or fragment.

    https://github.com/org/repo/pull/42/files?w=1  ->  github.com/org/repo/pull/{id}/files

    Single-page apps that route via the fragment (https://mail.example.test/#inbox/18c2f)
    keep the first fragment segment, because that is where their "screen" lives.
    """
    if not url:
        return None
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return None
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    segments = [s for s in parts.path.split("/") if s]
    segments = ["{id}" if _is_id_segment(s) else s for s in segments]
    pattern = host + ("/" + "/".join(segments) if segments else "")
    if parts.fragment and parts.fragment.startswith(("/", "!/")) or (parts.fragment and not segments):
        first = parts.fragment.lstrip("!/").split("/")[0].split("?")[0]
        if first:
            pattern += "#" + first
    return pattern


def screen_key(application: str, screen: str, url: str | None) -> str:
    """Identity of a screen: application + URL pattern, or application + screen name if there is no URL."""
    pattern = url_pattern(url)
    return f"{_norm_text(application)}|{pattern if pattern else _norm_text(screen)}"


def to_rows(doc: dict) -> dict:
    """Map a validated workflow document to row lists, one per load query."""
    session_id = doc["session_id"]
    excluded = doc.get("excluded_segments", [])

    rows: dict = {
        "session": {
            "id": session_id,
            "started_at": doc.get("started_at"),
            "duration_s": doc.get("duration_s"),
            "excluded_segments": len(excluded),
            "excluded_seconds": round(sum(max(0.0, s["t_end"] - s["t_start"]) for s in excluded), 1),
        },
        "workflows": [],
        "triggers": [],
        "screens": [],
        "steps": [],
        "next": [],
        "fields": [],
        "entities": [],
    }
    screens_seen: dict[str, dict] = {}

    for wi, wf in enumerate(doc["workflows"], start=1):
        wf_id = f"{session_id}:wf{wi}"
        rows["workflows"].append(
            {"id": wf_id, "session_id": session_id, "name": wf["name"], "outcome": wf.get("outcome")}
        )

        trig = wf.get("trigger")
        if trig:
            rows["triggers"].append(
                {
                    "id": f"{wf_id}:trigger",
                    "workflow_id": wf_id,
                    "type": trig["type"],
                    "sender": trig.get("from"),
                    "subject": trig.get("subject"),
                    "request": trig.get("request"),
                    "t": trig.get("t"),
                }
            )

        steps = sorted(wf["steps"], key=lambda s: s["order"])
        prev_id = None
        for step in steps:
            step_id = f"{wf_id}:s{step['order']}"
            key = screen_key(step["application"], step["screen"], step.get("url"))
            if key not in screens_seen:
                screens_seen[key] = {
                    "key": key,
                    "name": step["screen"],
                    "application": step["application"].strip(),
                    "url_pattern": url_pattern(step.get("url")),
                }
            rows["steps"].append(
                {
                    "id": step_id,
                    "workflow_id": wf_id,
                    "screen_key": key,
                    "order": step["order"],
                    "props": {
                        "order": step["order"],
                        "t_start": step["t_start"],
                        "t_end": step["t_end"],
                        "action": step["action"],
                        "description": step["description"],
                        "screen_name": step["screen"],
                        "window_title": step.get("window_title"),
                        "url": step.get("url"),
                    },
                }
            )
            if prev_id:
                rows["next"].append({"from_id": prev_id, "to_id": step_id})
            prev_id = step_id

            for field in step.get("fields", []):
                rows["fields"].append(
                    {
                        "step_id": step_id,
                        "screen_key": key,
                        "key": f"{key}|{_norm_text(field['label'])}",
                        "label": field["label"].strip(),
                        "value": field.get("value"),
                    }
                )
            for ent in step.get("entities", []):
                rows["entities"].append(
                    {
                        "step_id": step_id,
                        "key": f"{_norm_text(ent['type'])}|{_norm_text(ent['value'])}",
                        "type": _norm_text(ent["type"]),
                        "value": ent["value"].strip(),
                    }
                )

    rows["screens"] = list(screens_seen.values())
    return rows
