# Querying your graph through MCP

Any MCP client (Claude Desktop, Claude Code, VS Code, Cursor, ...) can query the workflow graph
through a Neo4j MCP server. Use it to check what your pipeline captured: ask the questions a new
colleague would ask ("How do I handle a review request that arrives by email?") and see whether
the graph can answer them.

Two options, both read-only. You only need one.

| Server | Install | Notes |
|---|---|---|
| Official Neo4j MCP server ([neo4j/mcp](https://github.com/neo4j/mcp)) | Binary `neo4j-mcp` from the GitHub releases, or the `mcp/neo4j` Docker image | Read-only mode hides write tools |
| `mcp-neo4j-cypher` ([neo4j-contrib/mcp-neo4j](https://github.com/neo4j-contrib/mcp-neo4j)) | `uvx mcp-neo4j-cypher` (needs [uv](https://docs.astral.sh/uv/)) | Exposes schema + read Cypher tools |

`mcp.example.json` contains a configuration for both. Copy the entry you want into your client's
MCP configuration (for Claude Desktop: `claude_desktop_config.json`; for Claude Code: `.mcp.json`
in the repo root) and adjust the password. Flags and environment variable names can change between
server versions, so check the server's README if a connection fails.

Useful prompt for the client:

> The Neo4j database contains captured work processes. Labels: Session, Workflow, Trigger, Step,
> Screen, Application, Field, Entity. Workflows have ordered steps (HAS_STEP {order}, NEXT),
> steps happen ON_SCREEN of an Application, FILLED fields and REFERENCE entities; workflows are
> TRIGGERED_BY a Trigger (usually an email). Use the full-text index `knowledge_text` to find
> starting points. Answer from the graph only.
