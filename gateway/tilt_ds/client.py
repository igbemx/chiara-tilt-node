from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Any

import requests


DEFAULT_TILT_NODE_URL = os.getenv(
    "TILT_NODE_URL",
    "http://b-softimax-arduino-tilt-0.maxiv.lu.se/tilt.json",
)
DEFAULT_REQUEST_TIMEOUT_S = float(os.getenv("TILT_REQUEST_TIMEOUT", "0.5"))
DEFAULT_CACHE_TTL_S = float(os.getenv("TILT_CACHE_TTL", "0.1"))


@dataclass(frozen=True)
class SensorReading:
    sensor_id: str
    valid: bool
    angle_x_deg: float
    angle_y_deg: float
    angle_z_deg: float
    accel_x_g: float
    accel_y_g: float
    accel_z_g: float
    temperature_c: float

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "SensorReading":
        return cls(
            sensor_id=str(payload["id"]),
            valid=bool(payload.get("valid", False)),
            angle_x_deg=float(payload.get("angle_x_deg", 0.0)),
            angle_y_deg=float(payload.get("angle_y_deg", 0.0)),
            angle_z_deg=float(payload.get("angle_z_deg", 0.0)),
            accel_x_g=float(payload.get("accel_x_g", 0.0)),
            accel_y_g=float(payload.get("accel_y_g", 0.0)),
            accel_z_g=float(payload.get("accel_z_g", 0.0)),
            temperature_c=float(payload.get("temperature_C", 0.0)),
        )


@dataclass(frozen=True)
class TiltSnapshot:
    fetched_at_s: float
    timestamp_ms: int
    ip_address: str
    mac_address: str
    sensors: tuple[SensorReading, ...]

    @classmethod
    def from_payload(cls, payload: dict[str, Any], fetched_at_s: float) -> "TiltSnapshot":
        sensors = tuple(SensorReading.from_payload(sensor) for sensor in payload.get("sensors", []))
        return cls(
            fetched_at_s=fetched_at_s,
            timestamp_ms=int(payload.get("timestamp_ms", 0)),
            ip_address=str(payload.get("ip_address", "")),
            mac_address=str(payload.get("mac_address", "")),
            sensors=sensors,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp_ms": self.timestamp_ms,
            "ip_address": self.ip_address,
            "mac_address": self.mac_address,
            "sensors": [
                {
                    "id": sensor.sensor_id,
                    "valid": sensor.valid,
                    "angle_x_deg": sensor.angle_x_deg,
                    "angle_y_deg": sensor.angle_y_deg,
                    "angle_z_deg": sensor.angle_z_deg,
                    "accel_x_g": sensor.accel_x_g,
                    "accel_y_g": sensor.accel_y_g,
                    "accel_z_g": sensor.accel_z_g,
                    "temperature_C": sensor.temperature_c,
                }
                for sensor in self.sensors
            ],
        }


class TiltNodeClient:
    def __init__(
        self,
        url: str = DEFAULT_TILT_NODE_URL,
        timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
        cache_ttl_s: float = DEFAULT_CACHE_TTL_S,
        session: requests.Session | None = None,
    ) -> None:
        self.url = self._normalize_url(url)
        self.timeout_s = timeout_s
        self.cache_ttl_s = cache_ttl_s
        self.session = session or requests.Session()
        self._snapshot: TiltSnapshot | None = None

    @staticmethod
    def _normalize_url(url: str) -> str:
        trimmed = url.rstrip("/")
        if trimmed.endswith("/tilt.json"):
            return trimmed
        return f"{trimmed}/tilt.json"

    def close(self) -> None:
        self.session.close()

    def get_snapshot(self, force: bool = False) -> TiltSnapshot:
        now = time.time()
        if (
            not force
            and self._snapshot is not None
            and (now - self._snapshot.fetched_at_s) <= self.cache_ttl_s
        ):
            return self._snapshot

        response = self.session.get(self.url, timeout=self.timeout_s)
        response.raise_for_status()
        payload = response.json()
        self._snapshot = TiltSnapshot.from_payload(payload, fetched_at_s=now)
        return self._snapshot
