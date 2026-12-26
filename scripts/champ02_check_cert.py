#!/usr/bin/env python3
"""Print local stand server certificate dates. Does not disable verification."""

from __future__ import annotations

import ssl
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: champ02_check_cert.py <ca-cert.pem> <server-cert.pem>", file=sys.stderr)
        return 2
    ca = Path(sys.argv[1])
    server = Path(sys.argv[2])
    ssl.create_default_context(cafile=str(ca))
    cert = ssl._ssl._test_decode_cert(str(server))
    not_after = cert.get("notAfter")
    print("server_notAfter=" + str(not_after))
    print("server_subject=" + str(cert.get("subject")))
    print("server_issuer=" + str(cert.get("issuer")))
    if not not_after:
        print("server cert has no notAfter", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
