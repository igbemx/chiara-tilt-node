#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time

import requests

from tilt_ds import DEFAULT_TILT_NODE_URL, TiltNodeClient


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Poll a CHIARA Tilt Node over HTTP and print the latest sensor values."
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_TILT_NODE_URL,
        help="Tilt-node base URL or full /tilt.json URL.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.5,
        help="HTTP timeout in seconds.",
    )
    parser.add_argument(
        "--cache-ttl",
        type=float,
        default=0.0,
        help="Client-side cache TTL in seconds.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Continuously poll and print the latest readings.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.5,
        help="Polling interval when --watch is used.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Print a human-readable summary instead of raw JSON.",
    )
    return parser.parse_args()


def format_snapshot(snapshot) -> str:
    lines = [
        f"timestamp_ms={snapshot.timestamp_ms} ip={snapshot.ip_address} mac={snapshot.mac_address}",
    ]
    for sensor in snapshot.sensors:
        lines.append(
            (
                f"{sensor.sensor_id}: valid={int(sensor.valid)} "
                f"X={sensor.angle_x_deg:.3f}deg Y={sensor.angle_y_deg:.3f}deg "
                f"Z={sensor.angle_z_deg:.3f}deg "
                f"Ax={sensor.accel_x_g:.4f}g Ay={sensor.accel_y_g:.4f}g Az={sensor.accel_z_g:.4f}g "
                f"T={sensor.temperature_c:.2f}C"
            )
        )
    return "\n".join(lines)


def print_snapshot(client: TiltNodeClient, pretty: bool) -> None:
    snapshot = client.get_snapshot(force=True)
    if pretty:
        print(format_snapshot(snapshot))
    else:
        print(json.dumps(snapshot.to_dict(), separators=(",", ":")))


def main() -> int:
    args = parse_args()
    client = TiltNodeClient(
        url=args.url,
        timeout_s=args.timeout,
        cache_ttl_s=args.cache_ttl,
    )
    try:
        if args.watch:
            while True:
                print_snapshot(client, pretty=args.pretty)
                sys.stdout.flush()
                time.sleep(args.interval)
        else:
            print_snapshot(client, pretty=args.pretty)
    except requests.RequestException as exc:
        print(f"Failed to fetch tilt data from {client.url}: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
