# CHIARA Tilt GUI

This folder contains the Python GUI, command-line tools, and helper modules for talking to the Portenta tilt node over HTTP.

## Install with Conda

```bash
cd /Users/igobei/sources/chiara-tilt-node/gui
conda env create -f environment.yml
conda activate chiara-tilt
```

If you already created the environment before this fix, update it with:

```bash
cd /Users/igobei/sources/chiara-tilt-node/gui
conda activate chiara-tilt
conda install -c conda-forge pyqt6 pyqtgraph requests
```

If you want to come back to Tango later, add it on top of that environment:

```bash
conda install -c conda-forge pytango
```

## Run the GUI

The fastest way to start the viewer with the current SoftiMAX defaults is:

```bash
cd /Users/igobei/sources/chiara-tilt-node/gui
conda activate chiara-tilt
python3 run_tilt_viewer.py
```

This uses:

- hostname `b-softimax-arduino-tilt-0.maxiv.lu.se`
- chamber length `76 mm`
- chamber width `46 mm`
- `sensor_A = upstream front`
- `sensor_B = downstream back`
- both sensors with `swap X/Y`, `X sign = +1`, `Y sign = -1`

If you want to pass everything explicitly:

```bash
python3 run_tilt_viewer.py --url http://b-softimax-arduino-tilt-0.maxiv.lu.se --length-mm 76 --width-mm 46
```

## Quick test against the node

The firmware serves sensor data from `http://<board-ip>/tilt.json`. In the current SoftiMAX setup, the default hostname is `b-softimax-arduino-tilt-0.maxiv.lu.se`.

```bash
cd /Users/igobei/sources/chiara-tilt-node/gui
python3 run_tilt_ds.py --url http://b-softimax-arduino-tilt-0.maxiv.lu.se --pretty
python3 run_tilt_ds.py --url http://b-softimax-arduino-tilt-0.maxiv.lu.se --watch --pretty --interval 0.5
```

You can also set `TILT_NODE_URL` and omit `--url`:

```bash
export TILT_NODE_URL=http://b-softimax-arduino-tilt-0.maxiv.lu.se
python3 run_tilt_ds.py --pretty
```

## GUI features

The viewer is a Qt desktop app with:

- large live pitch/roll and height numbers
- a chamber-plane sketch
- switchable angle and corner-height history plots
- a detailed numeric table in a separate popup window
- zeroing to the current pose for alignment work
- a selector for averaging both sensors or following one sensor only

Run it like this:

```bash
cd /Users/igobei/sources/chiara-tilt-node/gui
conda activate chiara-tilt
python3 run_tilt_viewer.py --url http://b-softimax-arduino-tilt-0.maxiv.lu.se --length-mm 76 --width-mm 46
```

You can change the chamber dimensions live inside the app. `Length` is the upstream/downstream distance used for `Pitch`, and `Width` is the back/front distance used for `Roll`. The height values are relative estimates derived from the current chamber tilt and those dimensions.

The app also lets you flip or swap the displayed X/Y axes for each sensor in case the two SCL3300 boards were mounted with different orientation.

By default the viewer assumes `sensor_A` sits at `upstream front`, `sensor_B` at `downstream back`, and both sensors use `swap X/Y`, `X sign = +1`, `Y sign = -1` so displayed `Pitch` and `Roll` match the current SoftiMAX setup.

## Python API

```python
from tilt_ds import GeometryCalibration, GeometryConfig, TiltNodeClient, build_chamber_pose

client = TiltNodeClient("http://b-softimax-arduino-tilt-0.maxiv.lu.se")
snapshot = client.get_snapshot(force=True)
pose = build_chamber_pose(snapshot, GeometryCalibration(), GeometryConfig())
print(pose.chamber_tilt_x_deg, pose.height_span_mm)
client.close()
```

## Tango hook

`tilt_ds/device.py` now reuses the same HTTP client logic and reads the node URL from `TILT_NODE_URL`, so the Tango device server can point at the Portenta without hardcoded hostnames.

## What the viewer can and cannot infer

With two tilt sensors on a rigid flat top surface, the viewer can estimate:

- chamber tilt around two axes
- relative corner-height changes across the top plane
- sensor-to-sensor consistency

It cannot recover absolute XYZ translation or chamber yaw from this sensor setup alone.
