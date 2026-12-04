"""Connection settings, read from environment variables or a local .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "schema" / "workflow.schema.json"


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing environment variables win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Neo4jSettings:
    uri: str
    user: str
    password: str
    database: str


def neo4j_settings() -> Neo4jSettings:
    _load_dotenv(REPO_ROOT / ".env")
    return Neo4jSettings(
        uri=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        user=os.environ.get("NEO4J_USERNAME", "neo4j"),
        password=os.environ.get("NEO4J_PASSWORD", "companybrain"),
        database=os.environ.get("NEO4J_DATABASE", "neo4j"),
    )


def get_driver():
    """Create a Neo4j driver from the settings above."""
    from neo4j import GraphDatabase

    s = neo4j_settings()
    return GraphDatabase.driver(s.uri, auth=(s.user, s.password)), s.database
