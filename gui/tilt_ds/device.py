from __future__ import annotations

import os

from .client import DEFAULT_CACHE_TTL_S, DEFAULT_TILT_NODE_URL, TiltNodeClient

try:
    import PyTango
except ImportError:  # pragma: no cover - optional dependency during local development
    PyTango = None


def _get_env_url() -> str:
    return os.getenv("TILT_NODE_URL", DEFAULT_TILT_NODE_URL)


if PyTango is not None:
    class TiltNodeDS(PyTango.Device_4Impl):
        def init_device(self):
            PyTango.Device_4Impl.init_device(self)
            self.client = TiltNodeClient(
                url=_get_env_url(),
                timeout_s=0.5,
                cache_ttl_s=DEFAULT_CACHE_TTL_S,
            )
            self.set_state(PyTango.DevState.ON)

        def _get_snapshot(self):
            return self.client.get_snapshot()

        def delete_device(self):
            if hasattr(self, "client"):
                self.client.close()

        def read_angle_x(self, attr):
            snapshot = self._get_snapshot()
            values = [sensor.angle_x_deg for sensor in snapshot.sensors]
            attr.set_value(values, len(values))

        def read_angle_y(self, attr):
            snapshot = self._get_snapshot()
            values = [sensor.angle_y_deg for sensor in snapshot.sensors]
            attr.set_value(values, len(values))

        def read_angle_z(self, attr):
            snapshot = self._get_snapshot()
            values = [sensor.angle_z_deg for sensor in snapshot.sensors]
            attr.set_value(values, len(values))

        def read_temperature_c(self, attr):
            snapshot = self._get_snapshot()
            values = [sensor.temperature_c for sensor in snapshot.sensors]
            attr.set_value(values, len(values))
else:
    class TiltNodeDS:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("PyTango is required to use TiltNodeDS.")
