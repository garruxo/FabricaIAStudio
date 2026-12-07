"""Local Linux deployment runner. All executable hooks come from local configuration."""
import argparse
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import tarfile
import tempfile
from urllib.parse import urlparse

import requests

import evolution_manifest as manifest


def run_command(argv, folder):
    if not isinstance(argv, list) or not argv or not all(isinstance(part, str) for part in argv):
        raise ValueError("Configura el comando local como una lista de argumentos.")
    subprocess.run(argv, cwd=folder, check=True, timeout=300)


def unpack(file, destination):
    total = 0
    with tarfile.open(file, "r:gz") as archive:
        for index, member in enumerate(archive):
            path = PurePosixPath(member.name)
            total += member.size
            if (index >= 20000 or total > 2 * manifest.MAX_PACKAGE or path.is_absolute()
                    or ".." in path.parts or not path.parts or not (member.isfile() or member.isdir())):
                raise ValueError("Contenido de paquete incompatible.")
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as file:
        json.dump(value, file)
        file.flush()
        os.fsync(file.fileno())
    Path(file.name).replace(path)


def switch(current, destination):
    temporary = current.with_name(".current-next")
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(destination, target_is_directory=True)
    temporary.replace(current)


@contextmanager
def locked(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".lock").open("a") as handler:
        fcntl.flock(handler, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def backup(root, job, paths):
    folder = root / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / (job + ".tar.gz")
    temporary = target.with_suffix(".part")
    try:
        temporary.unlink(missing_ok=True)
        with temporary.open("xb") as output:
            temporary.chmod(0o600)
            with tarfile.open(fileobj=output, mode="w:gz", dereference=False) as archive:
                for value in paths:
                    path = Path(value)
                    if not path.is_absolute() or not path.exists():
                        raise ValueError(f"No se puede copiar: {path}")
                    archive.add(path, arcname=str(path).lstrip("/"))
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


class Client:
    def __init__(self, config, token):
        if urlparse(config["url"]).scheme != "https" or not token or config.get("ca") is False:
            raise ValueError("EVOLUTION requiere HTTPS verificado y una credencial local.")
        self.config = config
        self.url = config["url"].rstrip("/") + "/api/evolution"
        self.headers = {"Authorization": "Bearer " + token}
        self.verify = config.get("ca") or True
        self.session = requests.Session()
        if config.get("client_cert") and config.get("client_key"):
            self.session.cert = (config["client_cert"], config["client_key"])
        self.root = Path(config["root"]).absolute()
        self.current = self.root / "current"
        self.transaction = self.root / "transaction.json"
        self.receipt = self.root / "receipt.json"
        self.component = config["component"]
        self.device = config["device"]
        if self.component not in {"central", "production", "linux-agent", "ps4-agent"}:
            raise ValueError("Componente no gestionable con el cliente Linux.")

    def api(self, method, path, body=None):
        response = self.session.request(method, self.url + path, headers=self.headers, json=body,
                                    verify=self.verify, allow_redirects=False, timeout=(6, 25))
        if response.status_code != 200:
            raise ValueError(f"EVOLUTION devolvió HTTP {response.status_code}.")
        return response.json()

    def stage(self, job, state, build=None):
        return self.api("POST", f"/jobs/{job}/state", {"state":state,"build":build})

    def rollback(self, transaction):
        # Shared data lives outside the release. Code rollback does not overwrite new user files.
        switch(self.current, Path(transaction["prior"]))
        run_command(self.config["restart"], self.current)
        run_command(self.config["health"], self.current)
        self.stage(transaction["job"], "rolled_back")
        self.transaction.unlink()

    def recover(self):
        if self.receipt.exists():
            receipt = json.loads(self.receipt.read_text())
            self.stage(receipt["job"], "installed", receipt["build"])
            self.transaction.unlink(missing_ok=True)
            self.receipt.unlink()
        if self.transaction.exists():
            transaction = json.loads(self.transaction.read_text())
            if Path(transaction["staged"]).resolve() == self.current.resolve():
                self.rollback(transaction)
            else:
                run_command(self.config["restart"], self.current)
                run_command(self.config["health"], self.current)
                self.stage(transaction["job"], "rolled_back")
                self.transaction.unlink()

    def apply(self, manual):
        if not self.current.is_symlink() or not self.current.is_dir():
            raise ValueError("Inicializa el enlace current con la versión instalada.")
        with locked(self.root):
            self.recover()
            record = self.current / "evolution-build.json"
            build = json.loads(record.read_text())["build"] if record.exists() else int(self.config["installed_build"])
            arch = platform.machine().lower()
            arch = {"amd64":"x86_64", "arm64":"aarch64"}.get(arch, arch)
            check = self.api("POST", f"/devices/{self.component}/{self.device}/check",
                             {"os":"linux","arch":arch,"build":build})
            job = check.get("job")
            if not job or (check["mode"] == "manual" and not manual):
                return check.get("available")
            job_id = job["id"]
            envelope = self.api("GET", f"/jobs/{job_id}/manifest")
            data = manifest.verify_manifest(base64.b64decode(envelope["payload"], validate=True),
                                            base64.b64decode(envelope["signature"], validate=True),
                                            Path(self.config["public_key"]))
            package = manifest.package_for(data, self.component, "linux", arch)
            if not package or package["file"] != envelope["file"] or package["build"] <= build:
                raise ValueError("Actualización incompatible o anterior a la instalada.")
            run_command(self.config["idle"], self.current)
            versions = self.root / "versions"
            versions.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=versions, prefix=".evolution-") as directory:
                temp = Path(directory)
                archive = temp / "release.tar.gz"
                destination = temp / "files"
                destination.mkdir()
                try:
                    with archive.open("wb") as target:
                        manifest.retrieve(self.url + f"/jobs/{job_id}/package", target,
                                          package["size"], package["sha256"],
                                          verify=self.verify, headers=self.headers, session=self.session)
                    self.stage(job_id, "prepared")
                    unpack(archive, destination)
                    write_json(destination / "evolution-build.json", {"build":package["build"],"tag":data["tag"]})
                    target = versions / (data["tag"] + "-" + job_id)
                    destination.replace(target)
                    run_command(self.config["idle"], self.current)
                    prior = self.current.resolve()
                    transaction = {"job":job_id,"prior":str(prior),"staged":str(target)}
                    write_json(self.transaction, transaction)
                    self.stage(job_id, "applying")
                    run_command(self.config["quiesce"], self.current)
                    backup(self.root, job_id, self.config["backup"])
                    switch(self.current, target)
                    run_command(self.config["restart"], self.current)
                    run_command(self.config["health"], self.current)
                except Exception:
                    if self.transaction.exists():
                        self.rollback(json.loads(self.transaction.read_text()))
                    else:
                        try:
                            self.stage(job_id, "failed")
                        except (requests.RequestException, ValueError):
                            pass
                    raise
                # Save a receipt before clearing rollback intent. A retry only confirms this build.
                write_json(self.receipt, {"job":job_id,"build":package["build"]})
                self.transaction.unlink()
                self.recover()
            return {"installed":package["build"],"tag":data["tag"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Ejecutar una actualización en política manual.")
    args = parser.parse_args()
    client = Client(json.loads(args.config.read_text()), os.environ.get("GENESIS_EVOLUTION_TOKEN"))
    print(json.dumps(client.apply(args.apply), ensure_ascii=False))


if __name__ == "__main__":
    main()
