"""Produce `examples/evidence_manifest.json`: a labeled record of the exact
tool calls Blast Radius makes against DataHub, and the responses it got back.

Honesty contract (read before changing this file): this script has exactly
two modes, and the output is labeled accordingly. There is no third mode that
dresses up canned data as live data.

  - "live"   — DATAHUB_GMS_URL and DATAHUB_TOKEN are set and reachable.
               Every request in the manifest is a real HTTP call made by
               `agent.datahub_client.DataHubClient` against that instance,
               and every response is whatever that instance actually
               returned, sanitized only to redact the token itself.
  - "replay" — no live instance is configured. The manifest is built from
               `tests/fixtures/mcp_replay_responses.json`, which are
               hand-authored, schema-accurate stand-ins for what a real
               instance ingested with `demo_repo/` would return (documented
               in that file). This mode exists so the manifest shape and the
               verification suite can be inspected and run with zero
               infrastructure — it is not a substitute for the "live" mode,
               and the manifest says so explicitly in its `label` and
               `notes` fields.

Usage:
    python scripts/record_evidence.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import get_settings
from agent.datahub_client import DataHubClient

REPO_ROOT = Path(__file__).resolve().parent.parent
REPLAY_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "mcp_replay_responses.json"
OUTPUT_PATH = REPO_ROOT / "examples" / "evidence_manifest.json"

DEMO_URN = "urn:li:dataset:(urn:li:dataPlatform:dbt,blast_radius_demo.marts.trip_duration_model,PROD)"


def _record_live() -> list[dict]:
    """Make real calls against a configured DataHub instance and record them."""
    settings = get_settings()
    client = DataHubClient(gms_url=settings.datahub_gms_url, token=settings.datahub_token)
    calls = []

    urn = client.resolve_urn("trip_duration_model")
    calls.append({"tool": "resolve_urn", "input": {"dataset_name": "trip_duration_model"}, "output": {"urn": urn}})

    downstream = client.get_downstream_lineage(urn)
    calls.append({"tool": "get_downstream_lineage", "input": {"urn": urn}, "output": [a.model_dump() for a in downstream]})

    for asset in downstream:
        owners = client.get_owners(asset.urn)
        calls.append({"tool": "get_owners", "input": {"urn": asset.urn}, "output": owners})
        assertions = client.get_existing_assertions(asset.urn)
        calls.append({"tool": "get_existing_assertions", "input": {"urn": asset.urn}, "output": assertions})

    return calls


def _record_replay() -> list[dict]:
    """Build the manifest from hand-authored, schema-accurate stand-ins,
    documented in tests/fixtures/mcp_replay_responses.json."""
    canned = json.loads(REPLAY_FIXTURE.read_text(encoding="utf-8"))
    calls = []
    for tool_name, io in canned.items():
        if tool_name.startswith("_"):
            continue
        calls.append({"tool": tool_name, "input": io["request"], "output": io["response"]})
    return calls


def main() -> None:
    settings = get_settings()
    is_live = bool(settings.datahub_gms_url and settings.datahub_token)

    tool_calls = _record_live() if is_live else _record_replay()

    manifest = {
        "label": "live" if is_live else "replay",
        "notes": (
            "Real HTTP tool calls and responses captured against a live, configured DataHub instance."
            if is_live
            else "Sanitized, replay evidence: no live DataHub instance was configured when this manifest was "
            "generated, so these tool_calls are built from hand-authored, schema-accurate stand-ins in "
            "tests/fixtures/mcp_replay_responses.json rather than a real instance. Re-run "
            "`python scripts/record_evidence.py` with DATAHUB_GMS_URL and DATAHUB_TOKEN set against a "
            "DataHub instance ingested with demo_repo/ to regenerate this file in 'live' mode."
        ),
        "tool_calls": tool_calls,
    }

    OUTPUT_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} (label={manifest['label']})")


if __name__ == "__main__":
    main()
