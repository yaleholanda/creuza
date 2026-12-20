"""
Runner Dual HTTP (:8000) + HTTPS (:8443) da Creuza para Intranet & Celular
==========================================================================
- Mantém http://localhost:8000 e http://<IP_LAN>:8000 funcionando normalmente.
- Gera automaticamente um certificado TLS local (X.509 com SAN para IP da LAN,
  hostname e localhost) em `backend/certs/` e sobe https://<IP_LAN>:8443 no
  mesmo processo (compartilhando Whisper STT e Kokoro TTS em memória).
- O HTTPS é obrigatório no Chrome Android e Safari iOS para liberar o microfone
  em endereços IP da rede local (192.168.x.x / 10.x.x.x).
"""

from __future__ import annotations

import asyncio
import datetime
import ipaddress
import os
import socket
from pathlib import Path
from typing import Tuple

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from app.main import app, get_lan_ip

BASE_DIR = Path(__file__).resolve().parent
CERTS_DIR = BASE_DIR / "certs"
CERT_FILE = CERTS_DIR / "creuza.crt"
KEY_FILE = CERTS_DIR / "creuza.key"
META_FILE = CERTS_DIR / "cert_meta.txt"

HTTP_PORT = int(os.environ.get("CREUZA_HTTP_PORT", "8000"))
HTTPS_PORT = int(os.environ.get("CREUZA_HTTPS_PORT", "8443"))


def ensure_local_tls_cert() -> Tuple[Path, Path]:
    """Generate (or reuse) a self-signed TLS certificate containing the current LAN IP SAN."""
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    lan_ip = get_lan_ip()
    hostname = socket.gethostname()
    meta_sig = f"{lan_ip}|{hostname}"

    if (
        CERT_FILE.exists()
        and KEY_FILE.exists()
        and META_FILE.exists()
        and META_FILE.read_text(encoding="utf-8").strip() == meta_sig
    ):
        return CERT_FILE, KEY_FILE

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Creuza Intranet Local"),
            x509.NameAttribute(NameOID.COMMON_NAME, lan_ip or "localhost"),
        ]
    )

    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    if hostname:
        san_entries.append(x509.DNSName(hostname))
        san_entries.append(x509.DNSName(f"{hostname}.local"))
    if lan_ip and lan_ip != "127.0.0.1":
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(lan_ip)))
        except ValueError:
            pass

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=True,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    KEY_FILE.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    META_FILE.write_text(meta_sig, encoding="utf-8")
    print(f"[HTTPS] Certificado TLS local gerado para IP {lan_ip} ({hostname}) em {CERT_FILE}")
    return CERT_FILE, KEY_FILE


async def serve_dual() -> None:
    cert_path, key_path = ensure_local_tls_cert()
    lan_ip = get_lan_ip()

    print("===============================================================")
    print(f"  PC Local:         http://localhost:{HTTP_PORT}")
    print(f"  Intranet HTTP:    http://{lan_ip}:{HTTP_PORT}")
    print(f"  Celular (HTTPS):  https://{lan_ip}:{HTTPS_PORT}  <-- Microfone Android/iOS")
    print("===============================================================")

    cfg_http = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=HTTP_PORT,
        log_level="info",
    )
    cfg_https = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=HTTPS_PORT,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
        log_level="info",
        lifespan="off",  # Startup/shutdown already executed once by HTTP server
    )

    srv_http = uvicorn.Server(cfg_http)
    srv_https = uvicorn.Server(cfg_https)

    await asyncio.gather(srv_http.serve(), srv_https.serve())


if __name__ == "__main__":
    asyncio.run(serve_dual())
