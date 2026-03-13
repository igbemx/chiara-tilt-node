<!-- .github/copilot-instructions.md -->
# Copilot / AI Agent Instructions for chiara-tilt-node (firmware)

Purpose
- Help an AI coding agent get productive quickly on this PlatformIO firmware repository.

Quick summary
- This is a small embedded firmware for the Portenta H7 using PlatformIO. Key responsibilities:
  - Read tilt sensors (SCL3300) via SPI: `src/chiara_scl3300.*` and `include/chiara_scl3300.h`.
  - Provide a (currently stub) webserver: `src/webserver.*` / `include/webserver.h`.
  - Global bootstrap and main loop in `src/main.cpp` which calls `scl_init()`, `config_init()`, `webserver_init()` and repeatedly `scl_update_all()` + `webserver_loop()`.

Big picture / architecture notes
- Single-process embedded app running on Portenta H7 (Arduino/PlatformIO). There is no OS-level separation beyond the main loop.
- Sensor layer: `chiara_scl3300` wraps the third-party `SCL3300` Arduino library. It:
  - Allocates one `SCL3300` instance per physical sensor.
  - Exposes `SCL_NUM_SENSORS` (currently 2), `scl_update_all()` and `scl_get_sample()`.
  - Uses placeholder CS pins (`D10`, `D11`) in `chiara_scl3300.cpp` — update to match wiring.
  - IDs: `"sensor_A"` and `"sensor_B"` (returned by `scl_get_sensor_id`).
- Web layer: `webserver.h/.cpp` are stubs — intended to serve HTTP endpoints from the device. Nothing implemented yet; fill in WiFi/Ethernet and request handlers here.
- Config layer: `config.h/.cpp` is a lightweight initializer for calibration/settings; expand when persistent settings are added.
- Observability: code prints sensor samples periodically on `Serial` from `main.cpp` (useful for debugging).

Key files to inspect
- `src/main.cpp` — startup and main loop; example calls: `scl_init(); config_init(); webserver_init();` and loop prints samples.
- `include/chiara_scl3300.h` / `src/chiara_scl3300.cpp` — sensor driver wrapper, sample struct `Scl3300Sample`, `SCL_NUM_SENSORS`.
- `include/webserver.h` / `src/webserver.cpp` — HTTP server entry points (currently TODOs).
- `platformio.ini` — build environments and board definitions (use this for env name and upload settings).

Build / test / deploy commands (concrete)
- Build: `platformio run --environment portenta_h7_m7`
- Upload to device (example from workspace):
  - `platformio run --target upload --environment portenta_h7_m7 --upload-port /dev/cu.usbmodem2102`
- Serial monitor: `platformio device monitor -e portenta_h7_m7` or `pio device monitor -e portenta_h7_m7`

Project-specific conventions and patterns
- File layout: headers in `include/`, implementations in `src/`.
- Sensor APIs return lightweight POD-style structs (`Scl3300Sample`) rather than dynamic allocations.
- The code uses `Serial` for simple observability — prefer adding structured JSON prints if integrating with external log parsers.
- Hardware pins are defined as constants in `chiara_scl3300.cpp` — change them there rather than scattering pin literals.
- SPI1 is used explicitly: `chiara_scl3300.cpp` declares `extern SPIClass SPI1;` and passes it to sensor initialization. This is specific to Portenta Hat wiring.
- Defensive returns: `scl_get_sample()` returns `g_samples[0]` on out-of-range index to avoid UB — preserve this pattern when adding similar accessors.
- CS pin setup: each sensor's CS pin is configured in `scl_init_sensor()` with `pinMode(cs, OUTPUT); digitalWrite(cs, HIGH);` before passing to the library.

Integration points & dependencies
- Third-party: uses the `SCL3300` Arduino library (see include in `chiara_scl3300.cpp`). Keep library version compatible with PlatformIO/Portenta.
- PlatformIO environment: `portenta_h7_m7` is the primary environment (check `platformio.ini`). Use that env for builds/uploads.
- SPI: `chiara_scl3300.cpp` uses `SPI1` (the secondary SPI port on Portenta H7 used for Portenta Hat modules). Code declares `extern SPIClass SPI1;`, calls `SPI1.begin()`, and passes `SPI1` to `dev.begin(cs, SPI1)`. Do not change to default `SPI` unless wiring changes.

How to add a new sensor or feature (example)
1. Add pin mapping in `src/chiara_scl3300.cpp` in `SCL_CS_PINS` and add a new ID in `SCL_IDS` (or increase `SCL_NUM_SENSORS` in `include/chiara_scl3300.h`).
2. Ensure device allocation in `scl_init()` and that `scl_update_all()` will iterate the new index.
3. Confirm `main.cpp` loops and serial printing still reference indices < `SCL_NUM_SENSORS`.

Operational notes / gotchas
- Portenta-specific: `chiara_scl3300.cpp` undefines a `CRC` macro before including `SCL3300.h` to avoid a conflict with mbed's macro. Keep that workaround.
- The CS pin placeholders (`D10`, `D11`) must be updated for real hardware wiring.
- Webserver is unimplemented — don't assume endpoints exist; implement `webserver_init()` and `webserver_loop()` before depending on HTTP features.

If you change build config
- Update `platformio.ini` only when you understand board/env implications. Prefer adding a new environment rather than changing the existing `portenta_h7_m7` unless necessary.

If anything in this doc is unclear or you want more depth (example HTTP endpoints, example JSON format for samples, CI steps), tell me which area to expand and I'll iterate.
