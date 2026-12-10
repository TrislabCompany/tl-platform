#!/usr/bin/env python3
"""Check that every part of the local telemetry stack answers. It only reads.

    python observability/check.py [--wait <seconds>]

Standard library only. Exit code 1 when a part does not answer in time.
"""

import argparse
import sys
import time
import urllib.request

PARTS = {
    "collector": "http://127.0.0.1:13133/",
    "prometheus": "http://127.0.0.1:19090/-/ready",
    "loki": "http://127.0.0.1:13100/ready",
    "tempo": "http://127.0.0.1:13200/ready",
    "grafana": "http://127.0.0.1:13000/api/health",
}


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the local telemetry stack.")
    parser.add_argument("--wait", type=int, default=0)
    deadline = time.monotonic() + parser.parse_args().wait
    waiting = dict(PARTS)
    while True:
        waiting = {name: url for name, url in waiting.items() if not answers(url)}
        if not waiting or time.monotonic() >= deadline:
            break
        time.sleep(3)
    for name in PARTS:
        print(f"  {'DOWN' if name in waiting else 'ok  '}  {name}")
    return 1 if waiting else 0


if __name__ == "__main__":
    sys.exit(main())
