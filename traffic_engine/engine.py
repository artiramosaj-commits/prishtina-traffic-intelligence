"""Traffic aggregation and ETA primitives for the Prishtina traffic POC.

This module deliberately does not claim to provide live traffic. It consumes
trip-scoped observations supplied by a future ingestion API and produces
quality-aware segment estimates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import median
from typing import Iterable, Optional


@dataclass(frozen=True)
class Observation:
    segment_id: str
    speed_kph: float
    observed_at: datetime
    contributor_token: str
    gps_accuracy_m: Optional[float] = None


@dataclass(frozen=True)
class TrafficAggregate:
    segment_id: str
    median_speed_kph: float
    contributor_count: int
    accepted_observation_count: int
    latest_observation_age_s: float
    median_absolute_deviation_kph: float
    confidence: float
    traffic_state: str


@dataclass(frozen=True)
class SegmentEstimate:
    segment_id: str
    length_m: float
    predicted_speed_kph: float
    confidence: float
    driving_seconds: float
    added_delay_seconds: float


@dataclass(frozen=True)
class RouteEstimate:
    total_distance_km: float
    eta_seconds: float
    confidence: float
    segments: tuple[SegmentEstimate, ...]

    @property
    def eta_minutes(self) -> float:
        return self.eta_seconds / 60.0


@dataclass(frozen=True)
class FilterConfig:
    max_age_seconds: float = 15 * 60
    future_tolerance_seconds: float = 120
    max_gps_accuracy_m: float = 50
    max_speed_kph: float = 180


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Observation timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


def classify_traffic(observed_speed_kph: float, baseline_speed_kph: float) -> str:
    """Classify speed relative to a reference speed, not absolute speed alone."""
    if baseline_speed_kph <= 0:
        raise ValueError("baseline_speed_kph must be greater than zero")
    ratio = max(0.0, observed_speed_kph) / baseline_speed_kph
    if ratio < 0.35:
        return "heavy"
    if ratio < 0.65:
        return "slow"
    if ratio < 0.85:
        return "moderate"
    return "free_flow"


def aggregate_observations(
    segment_id: str,
    observations: Iterable[Observation],
    *,
    now: Optional[datetime] = None,
    baseline_speed_kph: float = 30.0,
    config: FilterConfig = FilterConfig(),
) -> Optional[TrafficAggregate]:
    """Filter weak observations and give each contributor one vote.

    All observations passed here should already belong to the same road segment
    and a short aggregation window. Multiple pings from one contributor are
    reduced to that contributor's median speed before contributors are combined.
    """
    current_time = _require_aware(now or datetime.now(timezone.utc))
    by_contributor: dict[str, list[tuple[float, datetime]]] = {}

    for observation in observations:
        if observation.segment_id != segment_id:
            continue
        if not observation.contributor_token.strip():
            continue
        timestamp = _require_aware(observation.observed_at)
        age_s = (current_time - timestamp).total_seconds()
        if age_s < -config.future_tolerance_seconds or age_s > config.max_age_seconds:
            continue
        if observation.gps_accuracy_m is not None:
            if observation.gps_accuracy_m < 0 or observation.gps_accuracy_m > config.max_gps_accuracy_m:
                continue
        speed = observation.speed_kph
        if speed < 0 or speed > config.max_speed_kph:
            continue
        by_contributor.setdefault(observation.contributor_token, []).append((float(speed), timestamp))

    if not by_contributor:
        return None

    contributor_speeds: list[float] = []
    accepted_count = 0
    all_timestamps: list[datetime] = []
    for contributor_samples in by_contributor.values():
        contributor_speeds.append(float(median([sample[0] for sample in contributor_samples])))
        accepted_count += len(contributor_samples)
        all_timestamps.extend(sample[1] for sample in contributor_samples)

    observed_median = float(median(contributor_speeds))
    deviations = [abs(speed - observed_median) for speed in contributor_speeds]
    mad = float(median(deviations))
    latest = max(all_timestamps)
    latest_age_s = max(0.0, (current_time - latest).total_seconds())
    contributor_count = len(contributor_speeds)

    contributor_score = min(contributor_count / 5.0, 1.0)
    freshness_score = max(0.0, 1.0 - latest_age_s / config.max_age_seconds)
    agreement_score = max(0.0, 1.0 - mad / max(observed_median, 5.0))
    confidence = 0.50 * contributor_score + 0.30 * freshness_score + 0.20 * agreement_score

    # Explicit caps prevent a handful of contributors from looking like citywide truth.
    confidence_caps = {1: 0.35, 2: 0.55, 3: 0.70, 4: 0.85}
    confidence = min(confidence, confidence_caps.get(contributor_count, 1.0))
    confidence = max(0.0, min(1.0, confidence))

    return TrafficAggregate(
        segment_id=segment_id,
        median_speed_kph=observed_median,
        contributor_count=contributor_count,
        accepted_observation_count=accepted_count,
        latest_observation_age_s=latest_age_s,
        median_absolute_deviation_kph=mad,
        confidence=confidence,
        traffic_state=classify_traffic(observed_median, baseline_speed_kph),
    )


def predict_segment_speed(
    *,
    baseline_speed_kph: float,
    historical_speed_kph: Optional[float] = None,
    live_aggregate: Optional[TrafficAggregate] = None,
) -> tuple[float, float]:
    """Blend current observations with a historical or heuristic reference.

    baseline_speed_kph is a heuristic derived from OSM road tags; it is not a
    measured speed limit or actual free-flow speed. A future historical profile
    should replace it as the preferred reference when sample counts are adequate.
    """
    if baseline_speed_kph <= 0:
        raise ValueError("baseline_speed_kph must be greater than zero")
    reference = historical_speed_kph if historical_speed_kph and historical_speed_kph > 0 else baseline_speed_kph
    if live_aggregate is None:
        return float(reference), 0.0

    live_weight = min(max(live_aggregate.confidence, 0.0), 0.85)
    predicted = reference * (1.0 - live_weight) + live_aggregate.median_speed_kph * live_weight
    return max(3.0, float(predicted)), live_weight


def estimate_route(
    segments: Iterable[dict],
    *,
    aggregates_by_segment: Optional[dict[str, TrafficAggregate]] = None,
    historical_speeds_by_segment: Optional[dict[str, float]] = None,
) -> RouteEstimate:
    """Estimate ETA from directed segment records and optional extra delays.

    Each segment dictionary requires: segment_id, length_m, baseline_speed_kph.
    Optional values: intersection_delay_s, incident_delay_s.
    Avoid adding a signal delay if the observed speed already captures stop time.
    """
    aggregates = aggregates_by_segment or {}
    historical = historical_speeds_by_segment or {}
    estimates: list[SegmentEstimate] = []

    for segment in segments:
        segment_id = str(segment["segment_id"])
        length_m = float(segment["length_m"])
        baseline = float(segment["baseline_speed_kph"])
        if length_m < 0:
            raise ValueError("segment length cannot be negative")
        predicted_speed, confidence = predict_segment_speed(
            baseline_speed_kph=baseline,
            historical_speed_kph=historical.get(segment_id),
            live_aggregate=aggregates.get(segment_id),
        )
        driving_seconds = (length_m / 1000.0) / predicted_speed * 3600.0
        added_delay = max(0.0, float(segment.get("intersection_delay_s", 0.0)))
        added_delay += max(0.0, float(segment.get("incident_delay_s", 0.0)))
        estimates.append(SegmentEstimate(
            segment_id=segment_id,
            length_m=length_m,
            predicted_speed_kph=predicted_speed,
            confidence=confidence,
            driving_seconds=driving_seconds,
            added_delay_seconds=added_delay,
        ))

    total_distance = sum(item.length_m for item in estimates)
    total_time = sum(item.driving_seconds + item.added_delay_seconds for item in estimates)
    if total_distance > 0:
        route_confidence = sum(item.confidence * item.length_m for item in estimates) / total_distance
    else:
        route_confidence = 0.0

    return RouteEstimate(
        total_distance_km=total_distance / 1000.0,
        eta_seconds=total_time,
        confidence=route_confidence,
        segments=tuple(estimates),
    )
