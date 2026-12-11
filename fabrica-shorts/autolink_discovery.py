"""LAN discovery responder. It reads only the public TLS certificate."""
import hashlib
import os
import signal
import socket
import ssl
from pathlib import Path

PORT = 38421
QUERY = b"GENESIS_AUTOLINK_2"


def fingerprint():
    cert_file = Path(os.getenv("GENESIS_TLS_CERT", "/certificates/server.crt"))
    pem = cert_file.read_text().split("-----END CERTIFICATE-----", 1)[0]
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem + "-----END CERTIFICATE-----")).hexdigest()


def serve():
    https_port = int(os.getenv("GENESIS_HTTPS_PORT", "8443"))
    reply = f"{https_port} {fingerprint()}".encode("ascii")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", PORT))
        while True:
            payload, address = sock.recvfrom(128)
            if len(payload) == len(QUERY) + 16 and payload.startswith(QUERY):
                sock.sendto(payload + reply, address)


def terminate(_signal, _frame):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    serve()
