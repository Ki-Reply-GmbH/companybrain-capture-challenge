# The graph (optional)

You do not need any of this to build and test your pipeline: after the final we load your
`workflow.json` with exactly this ingestion, and `python -m companybrain.show` already previews what the
graph will contain. Use this folder when you want to query your own graph, e.g. to rehearse the Q&A for
your pitch ("How do I handle a review request that arrives by email?").

The ingestion is deterministic, with no LLM, so the graph reflects only what your pipeline wrote.

## Quickstart

Needs Docker (or Neo4j Desktop, or a free AuraDB instance).

```bash
docker compose -f graph/docker-compose.yml up -d       # browser: http://localhost:7474, user neo4j, password companybrain
pip install -r graph/requirements.txt

python -m companybrain.ingest examples/workflow.example.json
python -m companybrain.ingest output/workflow.json      # re-ingesting a session replaces it
python -m companybrain.ingest runs/*/output/workflow.json --wipe   # start from an empty database

python -m companybrain.search find "review request pull request"
python -m companybrain.search workflow "business trip"
python -m companybrain.search screens
python -m companybrain.search entity "#42"
python -m companybrain.search context "How do I book a business trip that my team lead asks for?"
```

Connection settings come from the environment (or a `.env` file in the repo root):
`NEO4J_URI` (default `bolt://localhost:7687`), `NEO4J_USERNAME` (`neo4j`), `NEO4J_PASSWORD`
(`companybrain`), `NEO4J_DATABASE` (`neo4j`).

## Graph model

```
(:Session)<-[:IN_SESSION]-(:Workflow)-[:TRIGGERED_BY]->(:Trigger)
(:Workflow)-[:HAS_STEP {order}]->(:Step)-[:NEXT]->(:Step)
(:Step)-[:ON_SCREEN]->(:Screen)-[:OF_APPLICATION]->(:Application)
(:Screen)-[:HAS_FIELD]->(:Field)<-[:FILLED {value}]-(:Step)
(:Step)-[:REFERENCES]->(:Entity)
```

| Label | Key | Properties | Comes from |
| --- | --- | --- | --- |
| Session | `id` | `started_at`, `duration_s`, `excluded_segments`, `excluded_seconds` | top level of `workflow.json` |
| Workflow | `id` = `<session>:wf<n>` | `name`, `outcome`, `session_id` | `workflows[]` |
| Trigger | `id` = `<workflow>:trigger` | `type`, `sender`, `subject`, `request`, `t` | `workflows[].trigger` |
| Step | `id` = `<workflow>:s<order>` | `order`, `t_start`, `t_end`, `action`, `description`, `screen_name`, `window_title`, `url` | `workflows[].steps[]` |
| Screen | `key` = application + URL pattern (or screen name if no URL) | `name`, `url_pattern` | step `application`, `url`, `screen` |
| Application | `name` | | step `application` |
| Field | `key` = screen key + label | `label`; the value sits on `FILLED` | step `fields[]` |
| Entity | `key` = type + value | `type`, `value` | step `entities[]` |

**Shared nodes.** Screens, applications, fields and entities are merged across workflows and sessions.
Steps on `https://github.com/org/repo/pull/42/files` and `.../pull/57/files` land on the same Screen
`github.com/org/repo/pull/{id}/files`, because numeric and hash-like path segments become `{id}` and query
strings are dropped. Webmail apps that route via the URL fragment keep its first segment
(`mail.example.test#inbox`). This is how process knowledge builds up, and why a correct, complete `url`
and a consistent `application` name are worth a lot: a wrong URL creates a screen nobody else shares.

**Full-text index.** `knowledge_text` covers Workflow, Trigger, Step, Screen and Entity (names,
descriptions, requests, subjects, window titles, URLs, entity values). `search find` and MCP clients
use it as the entry point.

## Example Cypher

```cypher
// A workflow step by step
MATCH (w:Workflow)-[:HAS_STEP]->(s:Step)-[:ON_SCREEN]->(sc:Screen)
WHERE w.name CONTAINS 'trip'
RETURN w.name, s.order, sc.name, s.action, s.description ORDER BY s.order;

// Which screens does reviewing a pull request involve?
MATCH (t:Trigger)<-[:TRIGGERED_BY]-(w:Workflow)-[:HAS_STEP]->(s:Step)-[:ON_SCREEN]->(sc:Screen)
WHERE toLower(t.request) CONTAINS 'review'
RETURN DISTINCT sc.name, sc.url_pattern;

// Fields entered on the checkout screen, with values
MATCH (sc:Screen)-[:HAS_FIELD]->(f:Field)<-[fl:FILLED]-(s:Step)
WHERE toLower(sc.name) CONTAINS 'checkout'
RETURN f.label, fl.value;

// Full-text entry point
CALL db.index.fulltext.queryNodes('knowledge_text', 'cost center hotel') YIELD node, score
RETURN labels(node)[0], coalesce(node.name, node.description, node.value), score LIMIT 10;
```

## Query it from an MCP client

Any MCP client (Claude Desktop, Claude Code, VS Code, Cursor, ...) can query the graph through a
Neo4j MCP server, read-only. You only need one of the two:

| Server | Install | Notes |
| --- | --- | --- |
| Official Neo4j MCP server ([neo4j/mcp](https://github.com/neo4j/mcp)) | binary `neo4j-mcp` from the GitHub releases, or the `mcp/neo4j` Docker image | read-only mode hides write tools |
| `mcp-neo4j-cypher` ([neo4j-contrib/mcp-neo4j](https://github.com/neo4j-contrib/mcp-neo4j)) | `uvx mcp-neo4j-cypher` (needs [uv](https://docs.astral.sh/uv/)) | schema + read Cypher tools |

[`mcp.example.json`](mcp.example.json) has an entry for both. Copy the one you want into your client's
MCP configuration (Claude Desktop: `claude_desktop_config.json`; Claude Code: `.mcp.json` in the repo
root). Flags and variable names can change between server versions; check the server's README if a
connection fails.

A useful system prompt for the client:

> The Neo4j database contains captured work processes. Labels: Session, Workflow, Trigger, Step,
> Screen, Application, Field, Entity. Workflows have ordered steps (HAS_STEP {order}, NEXT),
> steps happen ON_SCREEN of an Application, FILLED fields and REFERENCE entities; workflows are
> TRIGGERED_BY a Trigger (an email or chat message). Use the full-text index `knowledge_text` to find
> starting points. Answer from the graph only.
