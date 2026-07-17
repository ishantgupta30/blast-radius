# Architecture

## Data flow

```text
1. Developer opens/updates a PR against a dbt (or raw-SQL) repo
        │
2. GitHub Action (.github/workflows/blast-radius.yml) triggers on
   pull_request: [opened, synchronize, reopened]
        │
3. action/src/diff_parser.py diffs the before/after dbt manifest.json
   (or before/after raw SQL via sqlglot) -> list[ChangedModel]
        │
4. agent/graph.py's LangGraph pipeline runs, per changed model:
     resolve_urn -> fetch_lineage_and_owners -> fetch_ml_lineage
     -> fetch_assertions -> classify -> draft_report -> write_back
        │
   4a. agent/datahub_client.py reads DataHub via GraphQL:
       resolve_urn, get_downstream_lineage, get_ml_lineage, get_owners,
       get_existing_assertions
        │
   4b. agent/classify.py makes a DETERMINISTIC BREAKING/RISKY/SAFE decision
       per downstream asset (no LLM in the decision path), then optionally
       asks Claude to draft a one-sentence human-readable reason
        │
   4c. agent/writeback.py renders the PR comment markdown
        │
5. action/src/github_client.py posts the comment and sets a commit check
   status (failure if any asset is BREAKING)
        │
6. agent/datahub_client.py write-back: apply_tag (globalTags +
   structuredProperties aspects) and add_institutional_memory on every
   non-SAFE asset, linking back to the PR
        │
7. On PR merge/close, a second job re-runs the same pipeline with
   `--resolve`, which calls remove_tag to clear the risk annotation
        │
8. The next person who opens that asset in DataHub sees the (now cleared,
   or still-open) risk history — the graph remembers.
```

## Write-back table

| Write-back artifact | DataHub construct | Code |
|---|---|---|
| Risk flag on downstream asset | `globalTags` aspect, tag `blast_radius:at_risk:{level}` | `DataHubClient.apply_tag` |
| Structured risk record | `structuredProperties` aspect (PR url, level, timestamp, repo) | `DataHubClient.apply_tag` |
| Change audit trail | `institutionalMemory` aspect linking to the PR | `DataHubClient.add_institutional_memory` |
| Draft column documentation | `documentation` aspect, `proposed: true` (human-approved) | `DataHubClient.propose_column_description` |
| Resolution on merge | Tag removal | `DataHubClient.remove_tag`, `agent.writeback.resolve_risk` |

## Why GraphQL/REST rather than shelling out to an MCP server binary

This runs headless inside a GitHub Action container — there's no
interactive MCP client attached to receive tool-call results. DataHub's own
documented pattern for headless automation is direct GraphQL/REST calls (or
the `acryl-datahub` SDK), which is what `agent/datahub_client.py` uses. The
DataHub MCP Server exposes the *same underlying resolvers* as callable tools
for conversational agents; `skills/datahub-blast-radius/SKILL.md` documents
the equivalent tool-call sequence for that context, and every
`DataHubClient` method maps 1:1 to one documented query, so swapping this
client for an MCP tool-calling client later is a localized change.

## Risk classification: rule-based by design

`agent/classify.py`'s `classify_asset_risk` is a pure function with no LLM
involvement:

- **BREAKING** — the asset directly selects a column that was removed or
  renamed under its old name.
- **RISKY** — the asset selects a column whose type changed, or the asset
  already has a failing DataHub assertion.
- **SAFE** — neither condition holds.

The LLM (Claude, via the Anthropic API) is used only to draft the
human-readable `reason` string, and only if `ANTHROPIC_API_KEY` is set —
without it, a deterministic template string is used instead, and the
BREAKING/RISKY/SAFE decision is identical either way. This is a deliberate
scope cut from an earlier draft of this design, made specifically so a
misbehaving or unavailable LLM call can never silently downgrade a real
BREAKING finding.

## Risks and fallbacks

| Risk | Fallback |
|---|---|
| Column-level lineage not granular enough on a real instance | Falls back to table-level blast radius; still demoable, documented as a known limitation |
| DataHub write-back API friction on a specific self-hosted version | `apply_tag`'s `dry_run` mode still proves the payload shape is correct even if the live emit call needs adjustment for a specific server version |
| LLM call fails or times out | `_draft_reason_with_llm` catches all exceptions and falls back to the deterministic template reason; the risk decision is unaffected |
| GitHub Action network restrictions in some CI environments | `entrypoint.py --no-github` prints the report to stdout instead of posting, so the core analysis still runs and is inspectable in logs |
