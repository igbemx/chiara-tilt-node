#!/usr/bin/env python3
from __future__ import annotations

import argparse

from tilt_ds import DEFAULT_REQUEST_TIMEOUT_S, DEFAULT_TILT_NODE_URL
from tilt_ds.viewer import run_viewer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Launch the CHIARA chamber tilt viewer."
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_TILT_NODE_URL,
        help="Tilt-node base URL or full /tilt.json URL.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_REQUEST_TIMEOUT_S,
        help="HTTP timeout in seconds.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.25,
        help="Polling interval in seconds.",
    )
    parser.add_argument(
        "--length-mm",
        type=float,
        default=76.0,
        help="Initial chamber length along the upstream/downstream direction.",
    )
    parser.add_argument(
        "--width-mm",
        type=float,
        default=46.0,
        help="Initial chamber width along the back/front direction.",
    )
    parser.add_argument(
        "--depth-mm",
        type=float,
        default=None,
        help=argparse.SUPPRESS,
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    chamber_width_mm = args.depth_mm if args.depth_mm is not None else args.width_mm
    return run_viewer(
        url=args.url,
        timeout_s=args.timeout,
        interval_s=args.interval,
        chamber_length_mm=args.length_mm,
        chamber_width_mm=chamber_width_mm,
    )


if __name__ == "__main__":
    raise SystemExit(main())
