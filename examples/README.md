# examples/

Every file in this folder is **real, generated output** produced by actually
running Blast Radius's code (`scripts/generate_examples.py` and
`scripts/record_evidence.py`) against the fixtures in `tests/fixtures/`. None
of it is hand-written prose dressed up as a sample. Re-run those two scripts
at any time to confirm this — `scripts/verify.py` does exactly that and
fails loudly if the checked-in files here ever drift from what the code
currently produces.

- **`impact_report_breaking.md`** — the PR-comment markdown Blast Radius
  produces for the canonical demo scenario: `trip_duration_minutes` renamed
  to `duration_min` in `trip_duration_model`, without updating its two
  downstream consumers. Both downstream assets are correctly classified
  BREAKING; an unrelated third asset is correctly classified SAFE.
- **`impact_report_safe.md`** — the same rendering path for a genuinely
  additive, non-breaking change (a new column added, nothing downstream
  depends on it).
- **`writeback_payload.json`** — the exact MCP-shaped payload
  (`globalTags` + `structuredProperties` aspects) that `DataHubClient.apply_tag`
  would emit to a live DataHub instance for one BREAKING asset from the
  scenario above, captured via `apply_tag(..., dry_run=True)` so it's
  real, inspectable code output rather than a hand-typed guess at the shape.
- **`evidence_manifest.json`** — a labeled record of the tool calls Blast
  Radius makes against DataHub and the responses it received. As generated
  in this repo, it is labeled `"label": "replay"` because no live DataHub
  instance was configured when it was produced (see the file's own `notes`
  field and `scripts/record_evidence.py` for exactly what that means and how
  to regenerate it in `"label": "live"` mode against a real instance).

## What's intentionally NOT in this folder

Before/after screenshots of the DataHub UI showing the risk tag appear and
then clear require a live, ingested DataHub instance and can't be produced
by running code alone — those are captured in the demo video instead (see
`docs/architecture.md` and the Devpost submission for the video link). A
real, merged/open pull request against a live GitHub repository, and any
upstream PR to `datahub-project/datahub-skills`, are likewise external
artifacts that live on GitHub itself, not in this folder — see the README's
"Verifiable artifacts" section for direct links.
