# datahub-blast-radius

## What this skill does

Given a table/model name and a description of a proposed or already-made
schema change (a column being removed, renamed, or having its type changed),
this skill computes the downstream blast radius of that change using
DataHub's lineage graph, classifies each downstream asset's risk, and
optionally writes the finding back into DataHub as a tag and structured
property.

## When to use this skill

Use this skill when a user asks something like:
- "What will break if I drop/rename column X on table Y?"
- "What depends on this table, and is any of it going to break if I change Z?"
- "Show me the blast radius of this schema change before I open a PR."

Do not use this skill for read-only questions that don't involve a change
("what feeds into this dashboard?" — that's ordinary lineage browsing, not a
blast-radius question).

## Required inputs

- The name (or DataHub URN) of the table/model being changed.
- A description of the column-level change: which column, and whether it was
  removed, renamed (and to what), or had its type changed.
- Optionally, a PR URL — if provided and the user confirms, the skill writes
  the risk finding back into DataHub; if omitted, the skill only reports the
  analysis and skips write-back.

## Tool-call sequence

This mirrors exactly what `agent/graph.py`'s LangGraph pipeline does in CI;
the same method names below correspond 1:1 to `agent/datahub_client.py`'s
`DataHubClient` methods, so any MCP-compatible agent (Claude Code, Cursor,
or DataHub's own MCP Server client) can execute the same sequence as tool
calls instead of direct Python calls:

1. `resolve_urn(dataset_name)` — resolve the table/model name to a DataHub URN.
2. `get_downstream_lineage(urn, max_hops=2)` — fetch direct and near
   downstream consumers.
3. `get_ml_lineage(urn)` — fetch any ML features/models further downstream.
4. For each downstream asset: `get_owners(urn)` and
   `get_existing_assertions(urn)`.
5. Classify each asset deterministically (see `agent/classify.py`'s
   `classify_asset_risk`): BREAKING if it directly selects the
   removed/renamed column, RISKY if it selects a type-changed column or
   already has a failing assertion, otherwise SAFE.
6. Render a plain-language summary for the user (same shape as
   `render_pr_comment_markdown`, without requiring a GitHub PR context).
7. If the user has a PR/change reference and confirms write-back: call
   `apply_tag(urn, risk_level, pr_url, source_repo)` and
   `add_institutional_memory(urn, url, description)` for every non-SAFE
   asset.

## Output

A short table (asset, type, owner, risk level, reason) plus a one-line
recommendation (block/review/proceed), matching the PR-comment format this
project also produces in CI.

## Notes for skill maintainers

This skill is intentionally the *same* analysis Blast Radius runs in CI —
it is not a separate, simplified reimplementation. If `agent/classify.py`'s
rules change, this skill's behavior changes automatically for anyone
invoking it, since both paths call the same functions.
