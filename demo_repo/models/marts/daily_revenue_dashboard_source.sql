-- Simulates the query backing a BI dashboard. Directly selects
-- `trip_duration_minutes` from trip_duration_model, so this is the asset
-- Blast Radius should classify as BREAKING when that column is renamed.
select
    date_trunc('day', pickup_datetime) as trip_date,
    sum(fare_amount) as total_revenue,
    avg(trip_duration_minutes) as avg_trip_duration_minutes,
    count(*) as trip_count
from {{ ref('trip_duration_model') }}
group by 1
