# Blast Radius

**Stop silent breaking changes before they merge.** Blast Radius is a CI
agent that reads a pull request's dbt/SQL diff, walks DataHub's real
lineage graph to compute exactly which downstream tables, dashboards, and ML
models will break, blocks the merge if something actually will, and writes
the finding back into DataHub itself — so the catalog remembers the risk
even after the PR comment scrolls away.

Built for **Build with DataHub: The Agent Hackathon** (Production ML Agents,
combined with Agents That Do Real Work).

## The problem

A column gets renamed or dropped in a dbt model. CI passes, because dbt
tests aren't lineage-aware. The PR merges. Days later a dashboard shows
zeros, or an ML model's accuracy quietly drops, and someone spends an
afternoon manually tracing lineage backward to find the change that caused
it. Blast Radius moves that discovery to PR-review time, using the lineage
graph that's already sitting in DataHub.

## How it works

1. A GitHub Action triggers on every PR against a dbt/SQL repo.
2. `action/src/diff_parser.py` diffs the before/after dbt manifest (or raw
   SQL) to find exactly which columns were added, removed, renamed, or
   retyped.
3. `agent/datahub_client.py` reads DataHub's lineage graph, ownership, and
   existing data-quality assertions for every downstream consumer — tables,
   dashboards, ML features, and ML models.
4. `agent/classify.py` makes a **deterministic, rule-based** BREAKING /
   RISKY / SAFE decision per asset (an LLM only drafts the explanation text,
   never the decision — see [`docs/architecture.md`](docs/architecture.md)).
5. The Impact Report is posted as a PR comment and a GitHub check status is
   set (failing the check on BREAKING).
6. `agent/writeback.py` writes the finding back into DataHub as a tag and
   structured property on every affected asset, plus an audit-trail link to
   the PR — so anyone browsing the catalog sees the risk, not just the PR's
   reviewers.
7. On merge/close, a second job clears the tag so DataHub never shows stale
   risk.

```text
PR opened → GitHub Action → diff parser → DataHub (read lineage/owners)
   → classifier (rule-based + LLM prose) → PR comment + GitHub Check
   → DataHub write-back (tags/properties) → next viewer sees the risk
```

## Quickstart

Drop this into a repo with a dbt project:

```yaml
# .github/workflows/blast-radius.yml — see the full version in this repo,
# which also generates the before/after manifests for you.
- uses: your-org/blast-radius/action@main
  with:
    datahub_gms_url: ${{ secrets.DATAHUB_GMS_URL }}
    datahub_token: ${{ secrets.DATAHUB_TOKEN }}
    anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}   # optional
    github_token: ${{ secrets.GITHUB_TOKEN }}
    before_manifest_path: /tmp/manifest_before.json
    after_manifest_path: /tmp/manifest_after.json
```

Required secrets: `DATAHUB_GMS_URL`, `DATAHUB_TOKEN`. `ANTHROPIC_API_KEY` is
optional — without it, explanation text falls back to a deterministic
template and the risk decision is unaffected.

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in real values to hit a live DataHub instance

pytest tests/                         # unit tests, no network needed
python scripts/generate_examples.py   # regenerate examples/ from fixtures
python scripts/record_evidence.py     # regenerate examples/evidence_manifest.json
python scripts/verify.py              # run the full verification suite
```

Run the agent directly against the demo scenario without any CI:

```bash
PYTHONPATH=. python -c "
from scripts.scenarios import breaking_scenario
from agent.writeback import render_pr_comment_markdown
print(render_pr_comment_markdown(breaking_scenario()))
"
```

## Verifiable artifacts

Everything below is either checked into this repo and runnable right now, or
is an external artifact you can click and inspect directly:

- **Real dbt integration check**: [`docs/real_dbt_integration_check.md`](docs/real_dbt_integration_check.md)
  — `demo_repo/` actually runs (`dbt seed && dbt run` → `PASS=4 WARN=0 ERROR=0`),
  and the diff parser correctly detects the canonical rename against a
  manifest.json that dbt itself produced, not only against the hand-authored
  test fixture.
- **Tests + verification suite**: `pytest tests/` and
  `python scripts/verify.py` — both pass locally and in CI, and
  `scripts/verify.py` specifically checks that the canonical examples in
  `examples/` are byte-identical to what the current code produces from the
  fixtures, so the examples can't silently drift from reality.
- **Real generated examples**: `examples/` — see
  [`examples/README.md`](examples/README.md) for exactly how each file was
  produced.
- **Evidence manifest**: `examples/evidence_manifest.json` — a labeled
  record of tool calls/responses against DataHub. Labeled `"replay"` in this
  checked-in copy (no live DataHub instance was available at build time);
  regenerate it in `"live"` mode by pointing `DATAHUB_GMS_URL`/`DATAHUB_TOKEN`
  at a real, `demo_repo/`-ingested instance and re-running
  `python scripts/record_evidence.py`.
- **Open-source contribution**: `skills/datahub-blast-radius/` is the same
  skill submitted upstream to `datahub-project/datahub-skills` —
  `[ADD PR LINK once opened from your own GitHub account]`.
- **Real PR / CI run**: `[ADD LINK once this repo is pushed to GitHub and a
  demo PR is opened against demo_repo/ — the workflow in
  .github/workflows/blast-radius.yml runs automatically]`.
- **Demo video**: `[ADD LINK]` — see the Devpost submission for the
  scene-by-scene recording of a real red→green CI run.

## Repository layout

```text
blast-radius/
├── LICENSE, NOTICE, CONTRIBUTING.md, SECURITY.md
├── action/                # composite GitHub Action + entrypoint
├── agent/                 # core pipeline: models, config, DataHub client,
│                             classifier, write-back, LangGraph orchestration
├── demo_repo/              # a tiny dbt project (DuckDB) simulating nyc-taxi
├── examples/               # real generated outputs — see examples/README.md
├── skills/datahub-blast-radius/  # the skill contributed upstream
├── docs/architecture.md    # deeper data-flow + design-decision writeup
├── scripts/                # generate_examples.py, record_evidence.py, verify.py
└── tests/                  # pytest suite + fixtures
```

## License

Apache License 2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
