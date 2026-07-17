"""Generate `examples/impact_report_breaking.md`, `examples/impact_report_safe.md`,
and `examples/writeback_payload.json` by actually running the classifier and
report renderer against the fixtures in `tests/fixtures/`.

This script is the source of truth for those three files — they should never
be hand-edited. Run it again any time `agent/classify.py` or
`agent/writeback.py` changes, then re-run `scripts/verify.py` to confirm the
checked-in files still match.

Usage:
    python scripts/generate_examples.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.datahub_client import DataHubClient
from agent.writeback import render_pr_comment_markdown
from scripts.scenarios import breaking_scenario, safe_scenario

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = REPO_ROOT / "examples"


def main() -> None:
    EXAMPLES_DIR.mkdir(exist_ok=True)

    breaking_report = breaking_scenario()
    safe_report = safe_scenario()

    (EXAMPLES_DIR / "impact_report_breaking.md").write_text(
        render_pr_comment_markdown(breaking_report) + "\n", encoding="utf-8"
    )
    (EXAMPLES_DIR / "impact_report_safe.md").write_text(
        render_pr_comment_markdown(safe_report) + "\n", encoding="utf-8"
    )

    # Dry-run one BREAKING asset's write-back payload so examples/ contains a
    # real, inspectable MCP-shaped payload without needing a live DataHub
    # instance or credentials.
    client = DataHubClient(gms_url=None, token=None)
    breaking_asset_risk = next(r for r in breaking_report.asset_risks if r.level.value == "BREAKING")
    payload = client.apply_tag(
        urn=breaking_asset_risk.asset.urn,
        risk_level=breaking_asset_risk.level.value,
        pr_url="https://github.com/blast-radius-org/demo-analytics/pull/42",
        source_repo="blast-radius-org/demo-analytics",
        dry_run=True,
    )
    (EXAMPLES_DIR / "writeback_payload.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print("Wrote:")
    for f in ["impact_report_breaking.md", "impact_report_safe.md", "writeback_payload.json"]:
        print(f"  examples/{f}")


if __name__ == "__main__":
    main()
