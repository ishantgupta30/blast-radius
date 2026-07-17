"""Impact classification.

Design decision (deliberate risk reduction from the original plan): the
BREAKING / RISKY / SAFE decision is made by a deterministic, rule-based
function with zero LLM involvement. The LLM (via Anthropic's API) is used
ONLY to draft the human-readable `reason` string and, separately, to draft
documentation for newly added, undocumented columns. This means a
hallucinating or unavailable LLM can degrade the *quality of the prose* in a
report but can never silently downgrade a real BREAKING classification to
SAFE — the finding itself is always reproducible from the lineage data alone.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from agent.models import (
    AssetRisk,
    ChangedColumn,
    ChangedModel,
    ColumnChangeType,
    DownstreamAsset,
    ImpactReport,
    RiskLevel,
)

logger = logging.getLogger(__name__)

_CLASSIFY_SYSTEM_PROMPT = """You are writing a short, plain-English explanation for a data \
engineer reading a pull request review comment. You will be given: a changed column, its \
change type, a downstream asset that depends on it, and a risk level that has ALREADY been \
decided by deterministic rules (you are not deciding the risk level, only explaining it). \
Write one or two sentences, concrete and specific, naming the column and the asset. Do not \
hedge, do not add caveats about needing more information, and do not contradict the given \
risk level."""


def _removed_or_renamed_names(changed_columns: list[ChangedColumn]) -> set[str]:
    names: set[str] = set()
    for c in changed_columns:
        if c.change_type == ColumnChangeType.REMOVED:
            names.add(c.name)
        elif c.change_type == ColumnChangeType.RENAMED and c.old_name:
            names.add(c.old_name)
    return names


def _type_changed_names(changed_columns: list[ChangedColumn]) -> set[str]:
    return {c.name for c in changed_columns if c.change_type == ColumnChangeType.TYPE_CHANGED}


def classify_asset_risk(
    changed_columns: list[ChangedColumn],
    asset: DownstreamAsset,
    has_failing_assertions: bool,
) -> RiskLevel:
    """Pure, deterministic classification rule for a single downstream asset.

    - BREAKING: the asset directly consumes a column that was removed or
      renamed (i.e. the old name it depends on no longer exists).
    - RISKY: the asset consumes a column whose type changed, OR the asset
      already has a failing/existing DataHub assertion (a pre-existing
      quality signal that makes any upstream change riskier than usual).
    - SAFE: neither condition holds (e.g. the asset only consumes unrelated
      or newly ADDED columns).
    """
    removed_or_renamed = _removed_or_renamed_names(changed_columns)
    type_changed = _type_changed_names(changed_columns)
    consumed = set(asset.consumes_columns)

    if consumed & removed_or_renamed:
        return RiskLevel.BREAKING
    if (consumed & type_changed) or has_failing_assertions:
        return RiskLevel.RISKY
    return RiskLevel.SAFE


def _has_failing_assertions(assertions: list[dict[str, Any]]) -> bool:
    for a in assertions:
        run_events = (a.get("runEvents") or {}).get("runs", [])
        for run in run_events:
            if (run.get("result") or {}).get("type") == "FAILURE":
                return True
    return False


def _draft_reason_with_llm(
    changed_columns: list[ChangedColumn], asset: DownstreamAsset, level: RiskLevel
) -> str:
    """Call the Anthropic API to draft the explanation string. Falls back to
    a deterministic template (never blocks the pipeline) if no API key is
    configured or the call fails for any reason — this keeps
    `classify_impact` runnable in tests/CI without network access."""
    template = _fallback_reason(changed_columns, asset, level)
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return template

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        user_prompt = (
            f"Changed columns: {[c.model_dump() for c in changed_columns]}\n"
            f"Downstream asset: {asset.name} (type={asset.asset_type.value}), "
            f"consumes columns: {asset.consumes_columns}\n"
            f"Decided risk level: {level.value}\n"
            "Write the explanation now."
        )
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=200,
            system=_CLASSIFY_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        text_blocks = [b.text for b in response.content if getattr(b, "type", None) == "text"]
        drafted = " ".join(text_blocks).strip()
        return drafted or template
    except Exception as exc:  # pragma: no cover - network path
        logger.warning("LLM reason drafting failed (%s); using template reason", exc)
        return template


def _fallback_reason(changed_columns: list[ChangedColumn], asset: DownstreamAsset, level: RiskLevel) -> str:
    removed_or_renamed = _removed_or_renamed_names(changed_columns)
    type_changed = _type_changed_names(changed_columns)
    consumed = set(asset.consumes_columns)
    if level == RiskLevel.BREAKING:
        hit = next(iter(consumed & removed_or_renamed), "a column")
        return f"'{asset.name}' directly selects '{hit}', which no longer exists under its old name after this change."
    if level == RiskLevel.RISKY:
        if consumed & type_changed:
            hit = next(iter(consumed & type_changed))
            return f"'{asset.name}' consumes '{hit}', whose type changed; downstream computations may behave differently."
        return f"'{asset.name}' depends on the changed table and already has a failing DataHub assertion, raising the risk of this change."
    return f"'{asset.name}' does not depend on any changed, removed, or type-altered column."


def classify_impact(
    changed_model: ChangedModel,
    downstream: list[DownstreamAsset],
    assertions_by_urn: dict[str, list[dict[str, Any]]],
    use_llm: bool = True,
    generated_at: Optional[datetime] = None,
) -> ImpactReport:
    """Classify every downstream asset for one changed model and assemble the
    full `ImpactReport`."""
    asset_risks: list[AssetRisk] = []
    for asset in downstream:
        failing = _has_failing_assertions(assertions_by_urn.get(asset.urn, []))
        level = classify_asset_risk(changed_model.changed_columns, asset, failing)
        reason = (
            _draft_reason_with_llm(changed_model.changed_columns, asset, level)
            if use_llm
            else _fallback_reason(changed_model.changed_columns, asset, level)
        )
        asset_risks.append(AssetRisk(asset=asset, level=level, reason=reason))

    breaking = sum(1 for r in asset_risks if r.level == RiskLevel.BREAKING)
    risky = sum(1 for r in asset_risks if r.level == RiskLevel.RISKY)
    safe = sum(1 for r in asset_risks if r.level == RiskLevel.SAFE)
    summary = (
        f"{changed_model.model_name}: {breaking} BREAKING, {risky} RISKY, {safe} SAFE "
        f"downstream asset(s) out of {len(asset_risks)} evaluated."
    )

    return ImpactReport(
        changed_model=changed_model,
        asset_risks=asset_risks,
        summary=summary,
        generated_at=generated_at or datetime.now(timezone.utc),
    )
