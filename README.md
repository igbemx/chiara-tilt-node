# CHIARA Tilt Node

CHIARA Tilt Node is a small measurement and visualisation stack for reading two Murata SCL3300 inclinometer sensors on an Arduino Portenta H7, publishing the live values over Ethernet, and visualising chamber motion in a desktop viewer.

The current workflow is:

1. `firmware/` runs on the Portenta H7 + Hat Carrier.
2. The node exposes the latest sensor data over HTTP as `GET /tilt.json`.
3. `gateway/` polls that endpoint and provides:
   - a command-line monitor
   - a PyQt chamber-motion viewer
   - a Python API that can later be reused by Tango

## Hardware

This project currently targets:

- Arduino Portenta H7
- Arduino Portenta Hat Carrier
- 2x Murata SCL3300 sensor boards over SPI

The sensor node has been used with the following logical sensor names:

- `sensor_A`
- `sensor_B`

## Repository Layout

- `firmware/`: Portenta H7 firmware, PlatformIO project
- `gateway/`: Python client, CLI tools, and PyQt viewer
- `webui/`: separate web UI experiments
- `docs/`: additional notes

## Current Validated Setup

These are the current project defaults baked into the code:

- Hostname: `b-softimax-arduino-tilt-0.maxiv.lu.se`
- Sensor positions:
  - `sensor_A` = `upstream front`
  - `sensor_B` = `downstream back`
- Default sensor axis mapping for both sensors:
  - `swap X/Y = on`
  - `X sign = +1`
  - `Y sign = -1`
- Chamber geometry defaults:
  - `length = 76 mm`
  - `width = 46 mm`

In the viewer, the beamline naming is:

- `downstream back`
- `upstream back`
- `downstream front`
- `upstream front`

Current display conventions in the app:

- `Pitch` = angle along the upstream/downstream direction
- `Roll` = angle along the back/front direction
- Positive `Pitch` means the downstream side rises
- Positive `Roll` means the front side lowers

If the physical setup changes again, these defaults can still be overridden from the viewer controls.

## Firmware

The firmware lives in `firmware/` and is a PlatformIO project for `portenta_h7_m7`.

### What the firmware does

- initializes the two SCL3300 sensors over SPI
- polls the sensors periodically
- serves a simple HTTP status page at `/`
- serves machine-readable JSON at `/tilt.json`
- brings up Ethernet on the Hat Carrier

### Network behaviour

Current firmware network behaviour:

- tries DHCP first
- falls back to static IP `192.168.10.2` if DHCP is unavailable
- prints the assigned IP and MAC address on the serial port

The network configuration lives in:

- `firmware/include/config.h`
- `firmware/src/config.cpp`

### Build and upload

```bash
cd /Users/igobei/sources/chiara-tilt-node/firmware
~/.platformio/penv/bin/pio run
~/.platformio/penv/bin/pio run -t upload
~/.platformio/penv/bin/pio device monitor
```

The current `platformio.ini` includes a local upload and monitor port. If your serial device changes, either update `firmware/platformio.ini` or pass `--upload-port` / `--port` on the command line.

### Ethernet endpoints

- `GET /`: simple browser status page
- `GET /tilt.json`: latest sensor values as JSON

Example:

```bash
curl http://b-softimax-arduino-tilt-0.maxiv.lu.se/tilt.json
```

Example JSON payload:

```json
{
  "timestamp_ms": 58364,
  "ip_address": "192.168.10.2",
  "mac_address": "00:80:e1:3e:00:40",
  "sensors": [
    {
      "id": "sensor_A",
      "valid": true,
      "angle_x_deg": 0.065918,
      "angle_y_deg": 359.274902,
      "angle_z_deg": 89.269409,
      "accel_x_g": 0.001083,
      "accel_y_g": -0.012583,
      "accel_z_g": 0.995167,
      "temperature_C": 23.8254
    }
  ]
}
```

## Gateway and Viewer

The Python side lives in `gateway/`.

### Conda setup

```bash
cd /Users/igobei/sources/chiara-tilt-node/gateway
conda env create -f environment.yml
conda activate chiara-tilt
```

If the environment already exists and needs updating:

```bash
cd /Users/igobei/sources/chiara-tilt-node/gateway
conda activate chiara-tilt
conda install -c conda-forge pyqt6 pyqtgraph requests
```

Optional, for future Tango work:

```bash
conda install -c conda-forge pytango
```

### Quick CLI test

```bash
cd /Users/igobei/sources/chiara-tilt-node/gateway
conda activate chiara-tilt
python3 run_tilt_ds.py --pretty
python3 run_tilt_ds.py --watch --pretty --interval 0.5
```

By default the client uses:

- `http://b-softimax-arduino-tilt-0.maxiv.lu.se/tilt.json`

You can override that with:

```bash
export TILT_NODE_URL=http://some-other-hostname-or-ip
```

### Launch the desktop viewer

```bash
cd /Users/igobei/sources/chiara-tilt-node/gateway
conda activate chiara-tilt
python3 run_tilt_viewer.py
```

Or explicitly:

```bash
python3 run_tilt_viewer.py \
  --url http://b-softimax-arduino-tilt-0.maxiv.lu.se \
  --length-mm 76 \
  --width-mm 46
```

### Viewer features

- large live `Pitch`, `Roll`, and height numbers
- chamber-plane visualisation
- switchable history plot:
  - `Pitch / Roll history`
  - `Corner height history`
- popup position table
- `Zero Current Pose`
- sensor source selector:
  - average of valid sensors
  - `sensor_A` only
  - `sensor_B` only
- per-sensor axis and corner mapping controls

### Typical viewer workflow

1. Start the viewer.
2. Confirm the node is reachable and the values are updating.
3. Check the current sensor positions and axis mapping.
4. Click `Zero Current Pose` once the chamber is in the chosen reference position.
5. Move the chamber slowly and watch:
   - `Pitch`
   - `Roll`
   - corner heights
   - sensor agreement

## What the System Can and Cannot Infer

With two tilt sensors on a rigid flat top surface, the system can estimate:

- chamber tilt around two axes
- relative height changes across the top plane
- sensor-to-sensor consistency

It cannot recover:

- absolute XYZ translation
- yaw
- a full 6-DOF rigid-body pose

So the viewer is best understood as a plane-orientation and relative-height tool, not a full 3D tracker.

## Troubleshooting

### The viewer opens but there is no live data

Check the endpoint first:

```bash
curl http://b-softimax-arduino-tilt-0.maxiv.lu.se/tilt.json
```

If needed, override the URL explicitly:

```bash
export TILT_NODE_URL=http://b-softimax-arduino-tilt-0.maxiv.lu.se
```

### The board works directly on a Mac but not on the network

For direct cable tests, the firmware can fall back to static IP:

- node: `192.168.10.2`
- host: `192.168.10.1`
- subnet: `255.255.255.0`

### Ethernet link does not come up

Check:

- Hat Carrier Ethernet wiring
- cable and adapter
- `ETH CENTER TAP` switch position on the Hat Carrier
- serial logs from the firmware

### The wrong serial port is used for upload

Override it explicitly:

```bash
cd /Users/igobei/sources/chiara-tilt-node/firmware
~/.platformio/penv/bin/pio run -t upload --upload-port /dev/cu.usbmodem102
```

## Additional Notes

- `gateway/README.md` contains gateway-specific notes
- `firmware/README.md` contains a shorter firmware-specific summary
- the viewer defaults reflect the current MAX IV setup and can be changed later if the mechanics or sensor mounting change
