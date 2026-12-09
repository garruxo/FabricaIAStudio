"""Local API and ownership-aware Compose operations for the Tk desktop."""
import fcntl
import json
import os
import secrets
import socket
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

APP_DIR = Path(__file__).resolve().parent
API = "http://127.0.0.1:18080"
SERVICES = ("redis", "maestro", "portal_https", "autolink_discovery")


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class DesktopRuntime:
    def __init__(self, state_dir):
        self.command = ["docker", "compose", "-p", "genesis2", "-f", "docker-compose.yml",
                        "-f", "docker-compose.https.yml"]
        if os.getenv("GENESIS_DESKTOP_SENTINEL") == "1":
            self.command += ["-f", "docker-compose.sentinel.yml"]
        self.env = {**os.environ, "API_BIND": "127.0.0.1", "API_PORT": "18080", "GENESIS_HTTPS_PORT": "10443"}
        runtime = Path(f"/run/user/{os.getuid()}")
        lock_path = (runtime if runtime.is_dir() else state_dir) / "genesis2-desktop.lock"
        self.lock = lock_path.open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            raise RuntimeError("Otra instancia de MASTER STUDIO AI ya gestiona GÉNESIS.") from None
        self.owned = {}
        self.desired = False
        self.attempts = {}
        self.token = ""
        self.opener = build_opener(ProxyHandler({}), LocalOnly())

    def run(self, args, *, timeout=10, check=True):
        try:
            result = subprocess.run(args, cwd=APP_DIR, env=self.env, capture_output=True,
                                    text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError(f"No se pudo ejecutar {args[0]} o se agotó el tiempo.") from None
        if check and result.returncode:
            raise RuntimeError(f"{args[0]} no completó la operación ({result.returncode}).")
        return result

    def compose(self, *args, **kwargs):
        return self.run(self.command + list(args), **kwargs).stdout

    def read_token(self):
        token = self.compose("exec", "-T", "maestro", "python", "-c",
                             "from maestro import MASTER_API_TOKEN; print(MASTER_API_TOKEN)").strip()
        if not token or len(token.splitlines()) != 1:
            raise RuntimeError("No se pudo leer la credencial local de CENTRAL.")
        self.token = token
        return token

    def api(self, path, body=None, *, auth=True):
        headers = {"Accept":"application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + (self.token or self.read_token())
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        try:
            with self.opener.open(Request(API + path, data=data, headers=headers), timeout=3) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code == 401 or (error.code == 403 and body is None):
                self.token = ""
                raise RuntimeError("Credencial local no válida o caducada. Se volverá a consultar.") from None
            messages = {403:"Código incorrecto o acción no autorizada.", 404:"Solicitud ya no disponible.",
                        409:"La solicitud cambió o caducó.", 422:"Datos de autorización no válidos."}
            raise RuntimeError(messages.get(error.code, f"CENTRAL devolvió HTTP {error.code}.")) from None
        except (URLError, OSError, ValueError):
            raise RuntimeError("No se pudo consultar la API local de CENTRAL.") from None

    def action(self, role, device, body, reject):
        path = f"/api/desktop/requests/{role}/{quote(device, safe='')}"
        self.api(path + ("/reject" if reject else ""), body)

    def containers(self):
        raw = self.compose("ps", "--all", "--format", "json")
        if not raw.strip():
            return {}
        rows = json.loads(raw) if raw.lstrip().startswith("[") else [json.loads(line) for line in raw.splitlines()]
        return {row["Service"]:row for row in rows if row.get("Service")}

    def start(self):
        self.desired = True
        self.attempts.clear()
        if self.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=False).returncode:
            self.run(["systemctl", "--user", "--no-ask-password", "start", "docker.service"], check=False)
            if self.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=False).returncode:
                self.run(["systemctl", "--no-ask-password", "start", "docker.service"], check=False)
            if self.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=False).returncode:
                self.desired = False
                raise RuntimeError("Docker no está accesible. Comprueba el servicio y los permisos de esta cuenta.")
        services = self.compose("config", "--services").splitlines()
        self.start_missing(services)

    def start_missing(self, services):
        before = self.containers()
        missing = [name for name in services if before.get(name, {}).get("State") != "running"]
        if not missing:
            return
        try:
            self.compose("up", "-d", "--no-recreate", *missing, timeout=180)
        finally:
            after = self.containers()
            for name in missing:
                row = after.get(name, {})
                if row.get("ID"):
                    self.owned[name] = row["ID"]

    def services(self):
        rows = self.containers()
        if self.desired:
            retried = False
            for name, identifier in list(self.owned.items()):
                row = rows.get(name, {})
                if row.get("ID") == identifier and row.get("State") in {"exited", "dead"}:
                    attempts = self.attempts.get(name, 0)
                    if attempts < 3:
                        self.attempts[name] = attempts + 1
                        self.run(["docker", "start", identifier], timeout=20, check=False)
                        retried = True
            if retried:
                rows = self.containers()
        states = {name: "ausente" for name in SERVICES}
        for name, row in rows.items():
            state = row.get("State", "")
            health = row.get("Health", "")
            states[name] = ({"healthy":"preparado", "unhealthy":"error de salud", "starting":"arrancando"}.get(
                health, "ejecutándose · sin sonda") if state == "running" else state or "desconocido")
        if rows.get("autolink_discovery", {}).get("State") == "running":
            try:
                states["autolink_discovery"] = "preparado" if discovery_health() else "respuesta UDP inesperada"
            except OSError:
                states["autolink_discovery"] = "sin respuesta UDP"
        return states

    def busy(self):
        if not self.owned:
            return False
        rows = self.containers()
        workers = [row["Name"] for name, row in rows.items()
                   if name.startswith("worker_") and row.get("State") == "running"]
        return self.api("/api/desktop/activity", {"workers": len(workers)}).get("busy", True)

    def stop(self):
        self.desired = False
        rows = self.containers() if self.owned else {}
        owned = {name: identifier for name, identifier in self.owned.items()
                 if rows.get(name, {}).get("ID") == identifier and rows[name].get("State") in {"running", "restarting"}}
        shared = any(row.get("State") == "running" and name not in owned for name, row in rows.items())
        if shared:
            owned = {name: value for name, value in owned.items() if name not in {"redis", "maestro", "portal_https"}}
        for name in sorted(owned, key=lambda service: {"autolink_discovery":0,"portal_https":2,"maestro":3,"redis":4}.get(service,1)):
            self.run(["docker", "stop", "-t", "20", owned[name]], timeout=30)
        remaining = self.containers() if owned else {}
        if any(remaining.get(name, {}).get("ID") == identifier and remaining[name].get("State") == "running"
               for name, identifier in owned.items()):
            raise RuntimeError("Quedan servicios de esta instancia en ejecución.")
        self.owned.clear()
        self.token = ""


def discovery_health():
    probe = b"GENESIS_AUTOLINK_2" + secrets.token_bytes(16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(1)
        client.sendto(probe, ("127.0.0.1", 38421))
        response, _ = client.recvfrom(128)
    return response.startswith(probe) and response[len(probe):].startswith(b"10443 ")


def request_keys(snapshot):
    return {(role, row["id"], row.get("challenge")): row
            for role, field in (("master", "masters"), ("node", "nodes"))
            for row in snapshot.get(field, [])}
