# CHIARA Tilt Gateway

This folder contains Python-side helpers for talking to the Portenta tilt node over HTTP.

## Install

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## Quick test against the node

The firmware serves sensor data from `http://<board-ip>/tilt.json`.

```bash
cd /Users/igobei/sources/chiara-tilt-node/gateway
python3 run_tilt_ds.py --url http://192.168.10.2 --pretty
python3 run_tilt_ds.py --url http://192.168.10.2 --watch --pretty --interval 0.5
```

You can also set `TILT_NODE_URL` and omit `--url`:

```bash
export TILT_NODE_URL=http://192.168.10.2
python3 run_tilt_ds.py --pretty
```

## Python API

```python
from tilt_ds import TiltNodeClient

client = TiltNodeClient("http://192.168.10.2")
snapshot = client.get_snapshot(force=True)
for sensor in snapshot.sensors:
    print(sensor.sensor_id, sensor.angle_x_deg, sensor.temperature_c)
client.close()
```

## Tango hook

`tilt_ds/device.py` now reuses the same HTTP client logic and reads the node URL from `TILT_NODE_URL`, so the Tango device server can point at the Portenta without hardcoded hostnames.
