"""Loopback-only test with ephemeral certificates and a real TLS handshake."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import ssl
import subprocess
import threading
import time

import pytest
import requests
import uvicorn

import cluster
import portal_server
import sentinel
import synapse


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True)


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("sentinel-certificates")
    ca, ca_key = tmp_path / "ca.pem", tmp_path / "ca.key"
    openssl("req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1", "-subj", "/CN=Sentinel ephemeral lab",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash",
            "-out", ca, "-keyout", ca_key)

    def issue(name, serial, ext):
        cert, key, csr = (tmp_path / f"{name}.{suffix}" for suffix in ("pem", "key", "csr"))
        config = tmp_path / f"{name}.ext"
        config.write_text("basicConstraints=critical,CA:FALSE\n"
                          "keyUsage=critical,digitalSignature\n"
                          "subjectKeyIdentifier=hash\n"
                          "authorityKeyIdentifier=keyid:always\n" + ext)
        openssl("req", "-nodes", "-newkey", "rsa:2048", "-subj", f"/CN={name}", "-out", csr, "-keyout", key)
        openssl("x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-set_serial", serial,
                "-days", "1", "-extfile", config, "-out", cert)
        return str(cert), str(key)

    server_cert, server_key = issue("server", "0x1000", "subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\n")
    agent_cert = issue("agent", "0x1001", "extendedKeyUsage=clientAuth\n")
    another_cert = issue("another", "0x1002", "extendedKeyUsage=clientAuth\n")
    return ca, (server_cert, server_key), agent_cert, another_cert


def test_lab_certificates_have_strict_role_extensions(certificates):
    ca, server, agent, other = certificates

    def extensions(cert):
        return subprocess.check_output(["openssl", "x509", "-in", str(cert), "-noout",
            "-ext", "basicConstraints,keyUsage,extendedKeyUsage,subjectKeyIdentifier,authorityKeyIdentifier"],
            text=True)

    ca_ext = extensions(ca)
    assert "Basic Constraints: critical" in ca_ext and "CA:TRUE, pathlen:0" in ca_ext
    assert "Key Usage: critical" in ca_ext and "Certificate Sign, CRL Sign" in ca_ext
    assert "Subject Key Identifier:" in ca_ext
    for client, _ in (agent, other):
        client_ext = extensions(client)
        assert "Basic Constraints: critical" in client_ext and "CA:FALSE" in client_ext
        assert "Key Usage: critical" in client_ext and "Digital Signature" in client_ext
        assert "Certificate Sign" not in client_ext
        assert "TLS Web Client Authentication" in client_ext
        assert "TLS Web Server Authentication" not in client_ext
        assert "Authority Key Identifier:" in client_ext
        assert "Subject Key Identifier:" in client_ext
        openssl("verify", "-x509_strict", "-purpose", "sslclient", "-CAfile", ca, client)
        with pytest.raises(subprocess.CalledProcessError):
            openssl("verify", "-x509_strict", "-purpose", "sslserver", "-CAfile", ca, client)
    openssl("verify", "-x509_strict", "-purpose", "sslserver", "-verify_ip", "127.0.0.1",
            "-CAfile", ca, server[0])


def test_real_https_mtls_and_expiring_identity(tmp_path, monkeypatch, certificates):
    monkeypatch.setenv("GENESIS_SENTINEL", "enforce")
    monkeypatch.setenv("GENESIS_SENTINEL_REQUIRE_MTLS", "1")
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(synapse, "ROOT", tmp_path)
    ca, (server_cert, server_key), agent_cert, another_cert = certificates
    proxy_secret = tmp_path / "proxy-secret"
    proxy_secret.write_text("ephemeral-test-gateway-assertion")
    monkeypatch.setenv("GENESIS_SENTINEL_PROXY_SECRET_FILE", str(proxy_secret))
    node = cluster.register_node(cluster.NodeRegistration(name="Agente TLS de prueba",role="junior",
                                                          capabilities=["script"]))["node_id"]
    cluster.assign_departments(node, cluster.DepartmentAssignment(departments=["script"]))
    credential = {"Authorization": "Bearer " + sentinel.enroll(node, 1, "1001")}
    path = "/agent/api/cluster/nodes/" + node + "/tasks/next"

    upstream = socket.socket()
    upstream.bind(("127.0.0.1", 0))
    upstream.listen()
    site = f"https://127.0.0.1:{upstream.getsockname()[1]}"
    config = uvicorn.Config(portal_server.app, lifespan="off", log_level="error",
                            ssl_certfile=server_cert, ssl_keyfile=server_key, proxy_headers=False)
    uvicorn_server = uvicorn.Server(config)

    class Gateway(BaseHTTPRequestHandler):
        def do_GET(self):
            # The proxy derives these values from its TLS context, never from client headers.
            peer = self.connection.getpeercert()
            with requests.get(site + self.path, verify=str(ca), timeout=3,
                              headers={"Authorization": self.headers.get("Authorization", ""),
                                       "X-Genesis-Client-Serial": peer["serialNumber"],
                                       "X-Genesis-Proxy": proxy_secret.read_text()}) as response:
                self.send_response(response.status_code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(response.content)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as proxy:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(server_cert, server_key)
        context.load_verify_locations(cafile=str(ca))
        context.verify_mode = ssl.CERT_REQUIRED
        context.verify_flags |= ssl.VERIFY_X509_STRICT
        proxy.socket = context.wrap_socket(proxy.socket, server_side=True)
        gateway = f"https://127.0.0.1:{proxy.server_port}"
        service_thread = threading.Thread(target=lambda: uvicorn_server.run(sockets=[upstream]), daemon=True)
        proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
        service_thread.start()
        proxy_thread.start()
        try:
            for _ in range(100):
                if uvicorn_server.started:
                    break
                time.sleep(.025)
            assert uvicorn_server.started
            with pytest.raises(requests.RequestException):
                requests.get(gateway + path, verify=str(ca), timeout=3, headers=credential)
            assert requests.get(gateway + path, verify=str(ca), cert=another_cert,
                                timeout=3, headers={**credential, "X-Genesis-Client-Serial":"1001"}).status_code == 403
            assert requests.get(gateway + path, verify=str(ca), cert=agent_cert,
                                timeout=3, headers=credential).status_code == 200
            sentinel.revoke(node)
            assert requests.get(gateway + path, verify=str(ca), cert=agent_cert,
                                timeout=3, headers=credential).status_code == 403
        finally:
            proxy.shutdown()
            uvicorn_server.should_exit = True
            proxy_thread.join(5)
            service_thread.join(5)
