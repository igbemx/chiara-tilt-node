# CHIARA Tilt Node Firmware

This firmware reads the SCL3300 sensors over SPI on the Portenta H7 and serves the latest values over Ethernet through the Portenta Hat Carrier.

## Endpoints

- `GET /` shows a simple status page.
- `GET /tilt.json` returns the latest sensor values as JSON.

## Ethernet setup

The network settings live in [include/config.h](include/config.h) and [src/config.cpp](src/config.cpp).

- Default mode is DHCP.
- To use a fixed IP, set `use_dhcp` to `false` in [src/config.cpp](src/config.cpp) and edit `ip`, `dns`, `gateway`, and `subnet`.

When the board boots, it prints the assigned IP address on the serial console. Open that address in a browser, or fetch `http://<board-ip>/tilt.json`.
