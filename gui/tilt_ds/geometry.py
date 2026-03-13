from __future__ import annotations

from dataclasses import dataclass, field
import math
import time

from .client import TiltSnapshot


CORNER_ORDER = ("front_left", "front_right", "rear_left", "rear_right")
DISPLAY_SOURCE_AVERAGE = "average"
DISPLAY_SOURCE_SENSOR_A = "sensor_A"
DISPLAY_SOURCE_SENSOR_B = "sensor_B"


def _default_sensor_axes() -> dict[str, "SensorAxisConfig"]:
    return {
        # Both sensors are mounted with the same display-frame mapping:
        # swap X/Y, keep X positive, and invert Y so Pitch/Roll align with
        # the beamline convention used in the UI.
        "sensor_A": SensorAxisConfig(swap_xy=True, x_sign=1, y_sign=-1),
        "sensor_B": SensorAxisConfig(swap_xy=True, x_sign=1, y_sign=-1),
    }


def _default_sensor_corners() -> dict[str, str]:
    return {
        "sensor_A": "rear_right",
        "sensor_B": "front_left",
    }


def wrap_signed_deg(angle_deg: float) -> float:
    wrapped = math.fmod(angle_deg + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    return wrapped - 180.0


def angle_delta_deg(current_deg: float, reference_deg: float) -> float:
    return wrap_signed_deg(current_deg - reference_deg)


@dataclass(frozen=True)
class SensorAxisConfig:
    swap_xy: bool = False
    x_sign: int = 1
    y_sign: int = 1

    def transform(self, x_deg: float, y_deg: float) -> tuple[float, float]:
        if self.swap_xy:
            x_deg, y_deg = y_deg, x_deg
        return float(self.x_sign) * x_deg, float(self.y_sign) * y_deg


@dataclass(frozen=True)
class SensorZero:
    angle_x_deg: float
    angle_y_deg: float


@dataclass
class GeometryCalibration:
    sensor_zeros: dict[str, SensorZero] = field(default_factory=dict)
    reference_name: str = "raw"

    @property
    def is_calibrated(self) -> bool:
        return bool(self.sensor_zeros)


@dataclass
class GeometryConfig:
    chamber_length_mm: float = 76.0
    chamber_width_mm: float = 46.0
    sensor_axes: dict[str, SensorAxisConfig] = field(default_factory=_default_sensor_axes)
    sensor_corners: dict[str, str] = field(default_factory=_default_sensor_corners)


@dataclass(frozen=True)
class SensorPose:
    sensor_id: str
    valid: bool
    raw_angle_x_deg: float
    raw_angle_y_deg: float
    tilt_x_deg: float
    tilt_y_deg: float
    angle_z_deg: float
    accel_x_g: float
    accel_y_g: float
    accel_z_g: float
    temperature_c: float


@dataclass(frozen=True)
class ChamberPose:
    fetched_at_s: float
    timestamp_ms: int
    update_age_s: float
    ip_address: str
    mac_address: str
    reference_name: str
    display_source: str
    valid_sensor_count: int
    chamber_tilt_x_deg: float
    chamber_tilt_y_deg: float
    tilt_magnitude_deg: float
    slope_x_mm_per_m: float
    slope_y_mm_per_m: float
    height_span_mm: float
    sensor_height_delta_mm: float | None
    sensor_agreement_deg: float | None
    gradient_heading_deg: float | None
    corner_heights_mm: dict[str, float]
    sensors: tuple[SensorPose, ...]


def capture_calibration(snapshot: TiltSnapshot) -> GeometryCalibration:
    zeros: dict[str, SensorZero] = {}
    for sensor in snapshot.sensors:
        if not sensor.valid:
            continue
        zeros[sensor.sensor_id] = SensorZero(
            angle_x_deg=sensor.angle_x_deg,
            angle_y_deg=sensor.angle_y_deg,
        )
    return GeometryCalibration(sensor_zeros=zeros, reference_name="zeroed")


def _corner_positions_mm(config: GeometryConfig) -> dict[str, tuple[float, float]]:
    half_length = config.chamber_length_mm / 2.0
    half_width = config.chamber_width_mm / 2.0
    return {
        "front_left": (-half_length, half_width),
        "front_right": (half_length, half_width),
        "rear_left": (-half_length, -half_width),
        "rear_right": (half_length, -half_width),
    }


def _build_sensor_pose(
    sensor,
    calibration: GeometryCalibration,
    axis_config: SensorAxisConfig,
) -> SensorPose:
    raw_angle_x_deg = wrap_signed_deg(sensor.angle_x_deg)
    raw_angle_y_deg = wrap_signed_deg(sensor.angle_y_deg)

    zero = calibration.sensor_zeros.get(sensor.sensor_id)
    if zero is None:
        tilt_x_deg = raw_angle_x_deg
        tilt_y_deg = raw_angle_y_deg
    else:
        tilt_x_deg = angle_delta_deg(sensor.angle_x_deg, zero.angle_x_deg)
        tilt_y_deg = angle_delta_deg(sensor.angle_y_deg, zero.angle_y_deg)

    tilt_x_deg, tilt_y_deg = axis_config.transform(tilt_x_deg, tilt_y_deg)

    return SensorPose(
        sensor_id=sensor.sensor_id,
        valid=sensor.valid,
        raw_angle_x_deg=raw_angle_x_deg,
        raw_angle_y_deg=raw_angle_y_deg,
        tilt_x_deg=tilt_x_deg,
        tilt_y_deg=tilt_y_deg,
        angle_z_deg=wrap_signed_deg(sensor.angle_z_deg),
        accel_x_g=sensor.accel_x_g,
        accel_y_g=sensor.accel_y_g,
        accel_z_g=sensor.accel_z_g,
        temperature_c=sensor.temperature_c,
    )


def _compose_chamber_pose(
    *,
    fetched_at_s: float,
    timestamp_ms: int,
    ip_address: str,
    mac_address: str,
    reference_name: str,
    display_source: str,
    sensor_poses: tuple[SensorPose, ...],
    active_sensor_poses: list[SensorPose],
    config: GeometryConfig,
) -> ChamberPose:
    if active_sensor_poses:
        chamber_tilt_x_deg = sum(sensor.tilt_x_deg for sensor in active_sensor_poses) / len(
            active_sensor_poses
        )
        chamber_tilt_y_deg = sum(sensor.tilt_y_deg for sensor in active_sensor_poses) / len(
            active_sensor_poses
        )
    else:
        chamber_tilt_x_deg = 0.0
        chamber_tilt_y_deg = 0.0

    tilt_magnitude_deg = math.hypot(chamber_tilt_x_deg, chamber_tilt_y_deg)
    slope_x_mm_per_mm = math.tan(math.radians(chamber_tilt_x_deg))
    slope_y_mm_per_mm = math.tan(math.radians(chamber_tilt_y_deg))

    corner_positions = _corner_positions_mm(config)
    corner_heights = {
        name: (slope_x_mm_per_mm * x_mm) + (slope_y_mm_per_mm * y_mm)
        for name, (x_mm, y_mm) in corner_positions.items()
    }
    mean_height = sum(corner_heights.values()) / len(corner_heights)
    corner_heights = {
        name: height_mm - mean_height for name, height_mm in corner_heights.items()
    }

    if corner_heights:
        height_span_mm = max(corner_heights.values()) - min(corner_heights.values())
    else:
        height_span_mm = 0.0

    sensor_height_delta_mm: float | None = None
    corner_a = config.sensor_corners.get("sensor_A")
    corner_b = config.sensor_corners.get("sensor_B")
    if corner_a in corner_heights and corner_b in corner_heights:
        sensor_height_delta_mm = corner_heights[corner_b] - corner_heights[corner_a]

    all_valid_sensor_poses = [sensor for sensor in sensor_poses if sensor.valid]
    sensor_agreement_deg: float | None = None
    if len(all_valid_sensor_poses) >= 2:
        first = all_valid_sensor_poses[0]
        second = all_valid_sensor_poses[1]
        sensor_agreement_deg = math.hypot(
            first.tilt_x_deg - second.tilt_x_deg,
            first.tilt_y_deg - second.tilt_y_deg,
        )

    gradient_heading_deg: float | None = None
    if tilt_magnitude_deg > 1e-9:
        gradient_heading_deg = math.degrees(
            math.atan2(slope_y_mm_per_mm, slope_x_mm_per_mm)
        )

    return ChamberPose(
        fetched_at_s=fetched_at_s,
        timestamp_ms=timestamp_ms,
        update_age_s=max(0.0, time.time() - fetched_at_s),
        ip_address=ip_address,
        mac_address=mac_address,
        reference_name=reference_name,
        display_source=display_source,
        valid_sensor_count=len(active_sensor_poses),
        chamber_tilt_x_deg=chamber_tilt_x_deg,
        chamber_tilt_y_deg=chamber_tilt_y_deg,
        tilt_magnitude_deg=tilt_magnitude_deg,
        slope_x_mm_per_m=slope_x_mm_per_mm * 1000.0,
        slope_y_mm_per_m=slope_y_mm_per_mm * 1000.0,
        height_span_mm=height_span_mm,
        sensor_height_delta_mm=sensor_height_delta_mm,
        sensor_agreement_deg=sensor_agreement_deg,
        gradient_heading_deg=gradient_heading_deg,
        corner_heights_mm=corner_heights,
        sensors=sensor_poses,
    )


def build_chamber_pose(
    snapshot: TiltSnapshot,
    calibration: GeometryCalibration,
    config: GeometryConfig,
) -> ChamberPose:
    sensor_poses = tuple(
        _build_sensor_pose(
            sensor,
            calibration=calibration,
            axis_config=config.sensor_axes.get(sensor.sensor_id, SensorAxisConfig()),
        )
        for sensor in snapshot.sensors
    )

    return _compose_chamber_pose(
        fetched_at_s=snapshot.fetched_at_s,
        timestamp_ms=snapshot.timestamp_ms,
        ip_address=snapshot.ip_address,
        mac_address=snapshot.mac_address,
        reference_name=calibration.reference_name,
        display_source=DISPLAY_SOURCE_AVERAGE,
        sensor_poses=sensor_poses,
        active_sensor_poses=[sensor for sensor in sensor_poses if sensor.valid],
        config=config,
    )


def select_display_pose(
    pose: ChamberPose,
    config: GeometryConfig,
    display_source: str,
) -> ChamberPose:
    if display_source == DISPLAY_SOURCE_AVERAGE:
        return _compose_chamber_pose(
            fetched_at_s=pose.fetched_at_s,
            timestamp_ms=pose.timestamp_ms,
            ip_address=pose.ip_address,
            mac_address=pose.mac_address,
            reference_name=pose.reference_name,
            display_source=DISPLAY_SOURCE_AVERAGE,
            sensor_poses=pose.sensors,
            active_sensor_poses=[sensor for sensor in pose.sensors if sensor.valid],
            config=config,
        )

    active_sensor_poses = [
        sensor for sensor in pose.sensors if sensor.sensor_id == display_source and sensor.valid
    ]
    return _compose_chamber_pose(
        fetched_at_s=pose.fetched_at_s,
        timestamp_ms=pose.timestamp_ms,
        ip_address=pose.ip_address,
        mac_address=pose.mac_address,
        reference_name=pose.reference_name,
        display_source=display_source,
        sensor_poses=pose.sensors,
        active_sensor_poses=active_sensor_poses,
        config=config,
    )
