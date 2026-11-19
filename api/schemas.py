from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProbeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_id: UUID = Field(default_factory=uuid4)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    speed_kph: float = Field(ge=0, le=180)
    observed_at: datetime
    gps_accuracy_m: float = Field(default=15.0, ge=0, le=1000)
    heading_deg: Optional[float] = Field(default=None, ge=0, lt=360)

    @field_validator("observed_at")
    @classmethod
    def timestamp_must_include_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone, preferably Z/UTC")
        return value


class MapMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    probe: ProbeInput


class ObservationBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trip_token: str = Field(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    samples: list[ProbeInput] = Field(min_length=1, max_length=50)
    # When true, the API executes the same matching and INSERT statements but
    # rolls the transaction back before returning. This validates DB writes
    # without persisting test observations.
    dry_run: bool = False


class MapMatchResponse(BaseModel):
    matched: bool
    reason: Optional[str] = None
    segment_id: Optional[str] = None
    osm_way_id: Optional[int] = None
    road_name: Optional[str] = None
    highway: Optional[str] = None
    road_use: Optional[str] = None
    direction: Optional[str] = None
    distance_m: Optional[float] = None
    segment_bearing_deg: Optional[float] = None
    heading_difference_deg: Optional[float] = None
    match_confidence: Optional[float] = None
    direction_assessment: str = "not_checked"
    direction_confidence: Optional[float] = None

