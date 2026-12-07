"""Portable Evolution signature and package verification for CENTRAL and Linux clients."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlparse

import requests

MAX_MANIFEST = 512 * 1024
MAX_PACKAGE = 1024 * 1024 * 1024
COMPONENTS = {"central", "master", "node", "linux-agent", "ps4-agent", "production"}


def verify_manifest(raw, signature, public_key):
    if not raw or len(raw) > MAX_MANIFEST or len(signature) > 1024:
        raise ValueError("Tamaño de manifiesto o firma no válido.")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "signature"
        path.write_bytes(signature)
        result = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public_key),
                                 "-signature", str(path)], input=raw, capture_output=True, timeout=5)
        if result.returncode:
            raise ValueError("Firma del manifiesto no válida.")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("channel") != "stable":
        raise ValueError("Canal o esquema no válido.")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", str(data.get("tag", ""))):
        raise ValueError("Etiqueta estable no válida.")
    if not re.fullmatch(r"[a-f0-9]{40}", str(data.get("commit", ""))):
        raise ValueError("Revisión no válida.")
    packages = data.get("packages")
    if not isinstance(packages, list) or not packages or len(packages) > 100:
        raise ValueError("Catálogo no válido.")
    targets, names = set(), set()
    for package in packages:
        if not isinstance(package, dict):
            raise ValueError("Paquete no válido.")
        component, system, arch = (package.get(k) for k in ("component", "os", "arch"))
        target = (component, system, arch)
        android = component in {"master", "node"}
        name = package.get("file", "")
        if (component not in COMPONENTS or system != ("android" if android else "linux")
                or arch not in {"any", "x86_64", "aarch64", "armv7l"}
                or (component == "ps4-agent" and arch != "x86_64")
                or (android and arch != "any") or target in targets or name in names
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,100}", name)
                or not name.endswith(".apk" if android else ".tar.gz")
                or not re.fullmatch(r"[a-f0-9]{64}", str(package.get("sha256", "")))
                or type(package.get("size")) is not int or not 0 < package["size"] <= MAX_PACKAGE
                or type(package.get("build")) is not int or not 0 < package["build"] <= 2100000000):
            raise ValueError("Paquete o destino no válido.")
        targets.add(target)
        names.add(name)
    return data


def package_for(manifest, component, system, arch):
    compatible = [p for p in manifest["packages"] if p["component"] == component and p["os"] == system
                  and p["arch"] in {arch, "any"}]
    return next((p for p in compatible if p["arch"] == arch), compatible[0] if compatible else None)


def retrieve(url, output, size, sha256, *, verify=True, headers=None, session=None):
    """Hash exactly the bytes written; never expose a partial package as ready."""
    client = session or requests
    digest, written = hashlib.sha256(), 0
    with client.get(url, headers=headers, verify=verify, stream=True, timeout=(8, 40),
                    allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError(f"No se pudo descargar el paquete (HTTP {response.status_code}).")
        for chunk in response.iter_content(256 * 1024):
            written += len(chunk)
            if written > size:
                raise ValueError("El paquete excede el tamaño firmado.")
            output.write(chunk)
            digest.update(chunk)
    if written != size or digest.hexdigest() != sha256:
        raise ValueError("Tamaño o huella del paquete incorrectos.")


def github_host(url):
    address = urlparse(url)
    return (address.scheme == "https" and not address.username and not address.password
            and address.port in {None, 443}
            and address.hostname in {"api.github.com", "github.com", "release-assets.githubusercontent.com",
                                     "objects.githubusercontent.com", "github-releases.githubusercontent.com"})
