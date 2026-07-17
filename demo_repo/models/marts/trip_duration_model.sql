-- This is the model we "break" in the canonical demo scenario: the PR under
-- test renames `trip_duration_minutes` to `duration_min`, which silently
-- breaks every downstream model/dashboard/feature that still selects the
-- old column name.
select
    trip_id,
    pickup_datetime,
    dropoff_datetime,
    trip_distance,
    fare_amount,
    passenger_count,
    date_diff('minute', pickup_datetime, dropoff_datetime) as duration_min
from {{ ref('stg_taxi_trips') }}
