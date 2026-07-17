"""Tests for agent/classify.py. All tests here use `use_llm=False` and never
touch the network — they test the deterministic rule-based decision, which
is the part of the system that must never depend on an LLM call."""

from __future__ import annotations

from agent.classify import classify_asset_risk, classify_impact
from agent.models import (
    AssetType,
    ChangedColumn,
    ChangedModel,
    ColumnChangeType,
    DownstreamAsset,
    RiskLevel,
)


def _asset(consumes: list[str], **kwargs) -> DownstreamAsset:
    return DownstreamAsset(
        urn=kwargs.get("urn", "urn:li:dataset:(urn:li:dataPlatform:dbt,x.y.z,PROD)"),
        name=kwargs.get("name", "some_asset"),
        asset_type=kwargs.get("asset_type", AssetType.TABLE),
        owners=kwargs.get("owners", []),
        distance=kwargs.get("distance", 1),
        consumes_columns=consumes,
    )


def test_direct_consumer_of_removed_column_is_breaking():
    changed_columns = [ChangedColumn(name="foo", change_type=ColumnChangeType.REMOVED)]
    asset = _asset(consumes=["foo"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=False) == RiskLevel.BREAKING


def test_direct_consumer_of_old_name_in_rename_is_breaking():
    changed_columns = [ChangedColumn(name="new_name", change_type=ColumnChangeType.RENAMED, old_name="old_name")]
    asset = _asset(consumes=["old_name"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=False) == RiskLevel.BREAKING


def test_unrelated_asset_is_safe():
    changed_columns = [ChangedColumn(name="foo", change_type=ColumnChangeType.REMOVED)]
    asset = _asset(consumes=["unrelated_column"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=False) == RiskLevel.SAFE


def test_type_changed_consumer_is_risky():
    changed_columns = [ChangedColumn(name="foo", change_type=ColumnChangeType.TYPE_CHANGED, old_type="int", new_type="string")]
    asset = _asset(consumes=["foo"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=False) == RiskLevel.RISKY


def test_asset_with_failing_assertion_is_risky_even_if_unrelated_columns():
    changed_columns = [ChangedColumn(name="foo", change_type=ColumnChangeType.ADDED, new_type="int")]
    asset = _asset(consumes=["bar"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=True) == RiskLevel.RISKY


def test_added_column_alone_is_safe():
    changed_columns = [ChangedColumn(name="foo", change_type=ColumnChangeType.ADDED, new_type="int")]
    asset = _asset(consumes=["bar"])
    assert classify_asset_risk(changed_columns, asset, has_failing_assertions=False) == RiskLevel.SAFE


def test_classify_impact_end_to_end_produces_expected_summary():
    changed_model = ChangedModel(
        model_name="trip_duration_model",
        dataset_urn="urn:li:dataset:(urn:li:dataPlatform:dbt,x.y.trip_duration_model,PROD)",
        changed_columns=[ChangedColumn(name="duration_min", change_type=ColumnChangeType.RENAMED, old_name="trip_duration_minutes")],
    )
    downstream = [
        _asset(consumes=["trip_duration_minutes"], name="breaking_asset"),
        _asset(consumes=["unrelated"], name="safe_asset"),
    ]
    report = classify_impact(changed_model, downstream, assertions_by_urn={}, use_llm=False)
    assert report.highest_risk == RiskLevel.BREAKING
    levels = {r.asset.name: r.level for r in report.asset_risks}
    assert levels["breaking_asset"] == RiskLevel.BREAKING
    assert levels["safe_asset"] == RiskLevel.SAFE
    assert "1 BREAKING" in report.summary
