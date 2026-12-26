#!/usr/bin/env python3
"""Create a local CA and server cert for the isolated CHAMP-01 HTTPS stand.

Writes only under the stand directory. No production secrets.
"""

from __future__ import annotations

import argparse
import ipaddress
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def _lan_ips(extra: list[str]) -> list[str]:
    found: list[str] = []
    for value in extra:
        if value and value not in found:
            found.append(value)
    hostname = socket.gethostname()
    try:
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found:
                found.append(ip)
    except socket.gaierror:
        pass
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--ip", action="append", default=[])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ca_key_path = out_dir / "ca-key.pem"
    ca_cert_path = out_dir / "ca-cert.pem"
    server_key_path = out_dir / "server-key.pem"
    server_cert_path = out_dir / "server-cert.pem"
    if (
        not args.force
        and ca_cert_path.exists()
        and server_cert_path.exists()
        and server_key_path.exists()
    ):
        print(f"ca_cert={ca_cert_path}")
        print(f"server_cert={server_cert_path}")
        print(f"server_key={server_key_path}")
        print("reused=1")
        return 0

    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "MyWave CHAMP-01 local CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MyWave Event App stand"),
        ]
    )
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    san: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
    ]
    for raw in _lan_ips(args.ip):
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(raw)))
        except ValueError:
            san.append(x509.DNSName(raw))

    server_cert = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MyWave CHAMP-01 local stand")])
        )
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=14))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )

    def _write_key(path: Path, key: rsa.RSAPrivateKey) -> None:
        path.write_bytes(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )

    _write_key(ca_key_path, ca_key)
    _write_key(server_key_path, server_key)
    ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    server_cert_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))
    print(f"ca_cert={ca_cert_path}")
    print(f"server_cert={server_cert_path}")
    print(f"server_key={server_key_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
