"""Run a synthetic local example of traffic aggregation and ETA scoring."""
from datetime import datetime, timedelta, timezone

from traffic_engine.engine import Observation, aggregate_observations, estimate_route

now = datetime.now(timezone.utc)
observations = [
    Observation("seg-101", 12.0, now - timedelta(seconds=30), "driver-a", 6),
    Observation("seg-101", 13.0, now - timedelta(seconds=20), "driver-a", 7),
    Observation("seg-101", 14.0, now - timedelta(seconds=25), "driver-b", 8),
    Observation("seg-101", 11.0, now - timedelta(seconds=15), "driver-c", 5),
]

aggregate = aggregate_observations(
    "seg-101", observations, now=now, baseline_speed_kph=40
)

route = estimate_route(
    [
        {"segment_id": "seg-101", "length_m": 1200, "baseline_speed_kph": 40, "intersection_delay_s": 12},
        {"segment_id": "seg-102", "length_m": 800, "baseline_speed_kph": 30},
    ],
    aggregates_by_segment={"seg-101": aggregate} if aggregate else {},
    historical_speeds_by_segment={"seg-102": 24},
)

print("SYNTHETIC DATA ONLY — this is not live Prishtina traffic.\n")
print(f"Segment seg-101: {aggregate.median_speed_kph:.1f} km/h")
print(f"Independent contributors: {aggregate.contributor_count}")
print(f"Confidence: {aggregate.confidence:.0%}")
print(f"Traffic state: {aggregate.traffic_state}")
print(f"\nDemo route distance: {route.total_distance_km:.2f} km")
print(f"Demo route ETA: {route.eta_minutes:.1f} min")
print(f"Route confidence: {route.confidence:.0%}")
