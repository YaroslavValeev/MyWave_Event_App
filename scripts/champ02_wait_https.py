#!/usr/bin/env python3
"""Wait until a local HTTPS URL responds. Certificate verification stays on."""

from __future__ import annotations

import ssl
import sys
import time
import urllib.request


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: champ02_wait_https.py <ca-cert.pem> <url> <seconds>", file=sys.stderr)
        return 2
    cafile, url, seconds_raw = sys.argv[1], sys.argv[2], sys.argv[3]
    deadline = time.time() + int(seconds_raw)
    ctx = ssl.create_default_context(cafile=cafile)
    last_error = "not attempted"
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, context=ctx, timeout=30).read()
            return 0
        except Exception as exc:  # noqa: BLE001 — retry until deadline
            last_error = str(exc)
            time.sleep(2)
    print(last_error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
