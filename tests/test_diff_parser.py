"""Tests for action/src/diff_parser.py, exercised against the checked-in
dbt manifest fixtures (the same fixtures used to generate the canonical
examples in examples/)."""

from __future__ import annotations

from pathlib import Path

from action.src.diff_parser import get_changed_dbt_models, get_changed_sql_columns
from agent.models import ColumnChangeType

FIXTURES = Path(__file__).parent / "fixtures"


def test_rename_is_detected_as_single_rename_not_remove_plus_add():
    changed_models = get_changed_dbt_models(FIXTURES / "manifest_before.json", FIXTURES / "manifest_after.json")
    trip_duration = next(m for m in changed_models if m.model_name == "trip_duration_model")

    assert len(trip_duration.changed_columns) == 1
    change = trip_duration.changed_columns[0]
    assert change.change_type == ColumnChangeType.RENAMED
    assert change.old_name == "trip_duration_minutes"
    assert change.name == "duration_min"


def test_unchanged_models_are_not_returned():
    changed_models = get_changed_dbt_models(FIXTURES / "manifest_before.json", FIXTURES / "manifest_after.json")
    changed_names = {m.model_name for m in changed_models}
    # stg_taxi_trips, daily_revenue_dashboard_source, and feature_trip_duration
    # are untouched between the two fixture manifests and must not appear.
    assert "stg_taxi_trips" not in changed_names
    assert "daily_revenue_dashboard_source" not in changed_names
    assert "feature_trip_duration" not in changed_names
    assert changed_names == {"trip_duration_model"}


def test_added_column_is_detected():
    before = {"nodes": {"model.x.m": {"resource_type": "model", "name": "m", "columns": {"a": {"data_type": "int"}}}}}
    after = {
        "nodes": {
            "model.x.m": {
                "resource_type": "model",
                "name": "m",
                "columns": {"a": {"data_type": "int"}, "b": {"data_type": "double"}},
            }
        }
    }
    import json
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f_before:
        json.dump(before, f_before)
        before_path = f_before.name
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f_after:
        json.dump(after, f_after)
        after_path = f_after.name

    changed_models = get_changed_dbt_models(before_path, after_path)
    assert len(changed_models) == 1
    assert changed_models[0].changed_columns[0].change_type == ColumnChangeType.ADDED
    assert changed_models[0].changed_columns[0].name == "b"


def test_raw_sql_column_diff_detects_removed_column():
    before_sql = "select trip_id, trip_duration_minutes, fare_amount from trips"
    after_sql = "select trip_id, fare_amount from trips"
    diff = get_changed_sql_columns(before_sql, after_sql)
    assert len(diff.changed_columns) == 1
    assert diff.changed_columns[0].change_type == ColumnChangeType.REMOVED
    assert diff.changed_columns[0].name == "trip_duration_minutes"
