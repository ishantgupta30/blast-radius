-- Simulates an ML feature table consumed by a downstream trip-duration
-- prediction model. Also directly selects `trip_duration_minutes`, used for
-- the ML-lineage (training data -> feature -> model) demo path.
select
    trip_id,
    trip_distance,
    passenger_count,
    trip_duration_minutes as label_trip_duration_minutes
from {{ ref('trip_duration_model') }}
