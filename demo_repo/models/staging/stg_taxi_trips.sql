-- Staging model over the raw nyc-taxi sample data. In the real DataHub
-- nyc-taxi sample dataset this sources from the raw ingested trips table;
-- here it's backed by a small dbt seed (seeds/raw_taxi_trips.csv) so the
-- project runs standalone against DuckDB for the demo, with zero external
-- warehouse dependency.
select
    trip_id,
    pickup_datetime,
    dropoff_datetime,
    trip_distance,
    fare_amount,
    passenger_count
from {{ ref('raw_taxi_trips') }}
