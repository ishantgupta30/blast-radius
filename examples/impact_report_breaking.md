## 💥 Blast Radius Impact Report — `trip_duration_model`

_Generated 2026-07-20T12:00:00+00:00_

**trip_duration_model: 2 BREAKING, 0 RISKY, 1 SAFE downstream asset(s) out of 3 evaluated.**

| Asset | Type | Owner(s) | Risk | Reason |
|---|---|---|---|---|
| `daily_revenue_dashboard_source` | table | alice@example.com | 🔴 BREAKING | 'daily_revenue_dashboard_source' directly selects 'trip_duration_minutes', which no longer exists under its old name after this change. |
| `feature_trip_duration` | ml_feature | ml-platform@example.com | 🔴 BREAKING | 'feature_trip_duration' directly selects 'trip_duration_minutes', which no longer exists under its old name after this change. |
| `stg_taxi_trips_summary` | table | bob@example.com | 🟢 SAFE | 'stg_taxi_trips_summary' does not depend on any changed, removed, or type-altered column. |

🚫 **This PR will break at least one downstream asset.** Merging is blocked until the breaking change is resolved or explicitly acknowledged.

_This finding has been written back to DataHub as a tag and structured property on each affected asset, so it stays visible in the catalog even after this PR comment scrolls away._
