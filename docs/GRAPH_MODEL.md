# Graph model

`python -m companybrain.ingest` maps every `workflow.json` to this model. You do not write to Neo4j
yourself: the quality of the graph depends only on what your pipeline puts into `workflow.json`.

```
(:Session)<-[:IN_SESSION]-(:Workflow)-[:TRIGGERED_BY]->(:Trigger)
(:Workflow)-[:HAS_STEP {order}]->(:Step)-[:NEXT]->(:Step)
(:Step)-[:ON_SCREEN]->(:Screen)-[:OF_APPLICATION]->(:Application)
(:Screen)-[:HAS_FIELD]->(:Field)<-[:FILLED {value}]-(:Step)
(:Step)-[:REFERENCES]->(:Entity)
```

| Label | Key | Properties | Comes from |
|---|---|---|---|
| Session | `id` | `started_at`, `duration_s`, `excluded_segments`, `excluded_seconds` | top level of `workflow.json` |
| Workflow | `id` = `<session>:wf<n>` | `name`, `outcome`, `session_id` | `workflows[]` |
| Trigger | `id` = `<workflow>:trigger` | `type`, `sender`, `subject`, `request`, `t` | `workflows[].trigger` |
| Step | `id` = `<workflow>:s<order>` | `order`, `t_start`, `t_end`, `action`, `description`, `screen_name`, `window_title`, `url` | `workflows[].steps[]` |
| Screen | `key` = application + URL pattern (or screen name if no URL) | `name`, `url_pattern` | step `application`, `url`, `screen` |
| Application | `name` | | step `application` |
| Field | `key` = screen key + label | `label`; the value sits on `FILLED` | step `fields[]` |
| Entity | `key` = type + value | `type`, `value` | step `entities[]` |

## Shared nodes

Screens, applications, fields and entities are **merged across workflows and sessions**. Two steps on
`https://github.com/org/repo/pull/42/files` and `.../pull/57/files` land on the same Screen node
`github.com/org/repo/pull/{id}/files`, because numeric and hash-like path segments become `{id}` and
query strings are dropped. Webmail apps that route via the URL fragment keep its first segment
(`mail.example.test#inbox`). This is how process knowledge builds up: which screens a kind of
work passes through, and which fields matter there.

Consequence for your pipeline: a correct, complete `url` and a consistent `application` name are
worth a lot. A wrong URL creates a separate screen that no other workflow shares.

## Full-text index

`knowledge_text` covers Workflow, Trigger, Step, Screen and Entity (names, descriptions, requests,
subjects, window titles, URLs, entity values). `python -m companybrain.search find` and the MCP
server use it as the entry point.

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
