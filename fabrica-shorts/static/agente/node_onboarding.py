"""Auto-onboarding de IA local de un nodo GÉNESIS.

Al arrancar el agente, en segundo plano, cada equipo Linux comprueba si tiene Ollama con un modelo:
  - si lo tiene, lo usa (y lo deja seleccionado si no había ninguno);
  - si no, descarga uno CONSERVADOR para su hardware, sin pasos manuales;
  - si falta Ollama, solo lo instala cuando el equipo puede hacerlo sin pedir contraseña (root o sudo -n)
    y no es un contenedor; si no, lo deja anotado para el panel.
Nunca trabaja mientras el nodo ejecuta una tarea ni por encima del límite térmico. Android/Termux no se toca.

La decisión (plan) es una función pura para poder probarla; el bucle recibe sus dependencias del agente.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from pathlib import Path

RAM_SHARE_TOTAL = 0.40       # el modelo no ocupa más del 40 % de la RAM total…
RAM_SHARE_FREE = 0.60        # …ni del 60 % de la que está libre ahora
DISK_RESERVE_GB = 5.0        # siempre quedan 5 GB libres además del modelo
DEFAULT_MAX_TEMP_C = 80.0
RETRY_SECONDS = 3600
WAIT_SECONDS = 600
MAX_ATTEMPTS = 3


def is_android() -> bool:
    return ("com.termux" in os.getenv("PREFIX", "") or bool(os.getenv("TERMUX_VERSION"))
            or Path("/system/build.prop").exists())


def in_container() -> bool:
    return Path("/.dockerenv").exists() or bool(os.getenv("container"))


def can_install_system() -> bool:
    """Root, o sudo que no pide contraseña. Nunca se pregunta nada al usuario."""
    if in_container():
        return False
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return True
    if not shutil.which("sudo"):
        return False
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def is_render_node(node_type: str, capabilities: list[str]) -> bool:
    """Equipos cuyo propósito es renderizar: la IA es secundaria y se queda un escalón por debajo."""
    return node_type == "ps4" or any(c in capabilities for c in ("render", "video"))


def budget_mb(ram_total_mb: int, ram_available_mb: int) -> int:
    return int(min(ram_total_mb * RAM_SHARE_TOTAL, ram_available_mb * RAM_SHARE_FREE))


def pick_model(catalog: list[dict], ram_total_mb: int, ram_available_mb: int, disk_free_gb: float,
               cores: int, render_node: bool) -> tuple[dict | None, str]:
    budget = budget_mb(ram_total_mb, ram_available_mb)
    fitting = [m for m in catalog
               if m["ram_mb"] <= budget and m["min_cores"] <= cores
               and m["disk_gb"] * 1.25 + DISK_RESERVE_GB <= disk_free_gb]
    reason = (f"presupuesto {budget} MB de RAM (40 % del total, 60 % de la libre), "
              f"{disk_free_gb:.1f} GB libres con {DISK_RESERVE_GB:.0f} GB de reserva, {cores} núcleos")
    if not fitting:
        return None, "no cabe ningún modelo: " + reason
    if render_node and len(fitting) > 1:
        fitting = fitting[:-1]
        reason += "; nodo de render, un escalón por debajo"
    return fitting[-1], reason


def plan(profile: dict, catalog: list[dict], *, node_type: str, capabilities: list[str],
         system: str, android: bool, enabled: bool, can_install: bool) -> dict:
    """Qué hacer con la IA de este nodo. Devuelve {"action": skip|use|pull|start|install, ...}."""
    if not enabled:
        return {"action": "skip", "reason": "desactivado con NODE_AUTO_AI=0"}
    if android:
        return {"action": "skip", "reason": "Android: la IA local no se instala sola"}
    if system != "linux":
        return {"action": "skip", "reason": f"solo Linux (este es {system})"}
    installed = [m for m in profile.get("installed_models", []) if m]
    if profile.get("ollama_available") and installed:
        selected = profile.get("selected_model", "")
        if selected in installed:
            return {"action": "use", "model": selected, "reason": "ya tiene su modelo"}
        names = [m["name"] for m in catalog]
        known = [m for m in names if m in installed]
        best, _ = pick_model([m for m in catalog if m["name"] in known], profile.get("ram_total_mb", 0),
                             profile.get("ram_available_mb", 0), 10 ** 6, profile.get("cpu_cores", 1),
                             False)
        if not best:   # modelos fuera del catálogo: no se toca la elección actual del nodo
            return {"action": "use", "model": installed[0], "reason": "usa los modelos que ya tenía"}
        return {"action": "use", "model": best["name"], "select": True, "reason": "usa el modelo que ya tenía"}
    if not profile.get("ollama_available"):
        if shutil.which("ollama"):
            return {"action": "start", "reason": "Ollama instalado pero parado"}
        if can_install:
            return {"action": "install", "reason": "falta Ollama y el equipo puede instalarlo sin contraseña"}
        return {"action": "skip", "reason": "falta Ollama; instálalo con permisos de administrador "
                                            "(curl -fsSL https://ollama.com/install.sh | sh)"}
    model, reason = pick_model(catalog, profile.get("ram_total_mb", 0), profile.get("ram_available_mb", 0),
                               profile.get("disk_free_gb", 0.0), profile.get("cpu_cores", 1),
                               is_render_node(node_type, capabilities))
    if not model:
        return {"action": "skip", "reason": reason}
    return {"action": "pull", "model": model["name"], "reason": reason}


def llm_options(cores: int) -> dict:
    """Tope de CPU para la IA local: deja siempre un núcleo libre para el sistema y el agente."""
    return {"num_thread": max(1, cores - 1)}


def run(*, profile_fn, setup_fn, busy_fn, temp_fn, catalog: list[dict], node_type: str,
        capabilities: list[str], log=print, sleep=time.sleep, max_rounds: int | None = None) -> dict:
    """Bucle del onboarding. Termina cuando el nodo usa un modelo o cuando no hay nada que hacer."""
    enabled = os.getenv("NODE_AUTO_AI", "1") != "0"
    max_temp = float(os.getenv("NODE_MAX_TEMP_C", os.getenv("PS4_MAX_TEMP_C", DEFAULT_MAX_TEMP_C)
                               if node_type == "ps4" else DEFAULT_MAX_TEMP_C))
    attempts, rounds, step = 0, 0, {}
    install_ok = None
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        if busy_fn():
            sleep(WAIT_SECONDS); continue
        temp = temp_fn()
        if temp and temp >= max_temp:
            log(f"[IA] Onboarding en pausa térmica: {temp:.0f} °C")
            sleep(WAIT_SECONDS); continue
        if install_ok is None:
            install_ok = can_install_system()
        step = plan(profile_fn(), catalog, node_type=node_type, capabilities=capabilities,
                    system=platform.system().lower(), android=is_android(), enabled=enabled,
                    can_install=install_ok)
        action = step["action"]
        if action == "skip":
            log(f"[IA] Sin onboarding: {step['reason']}")
            return step
        if action == "use":
            if step.get("select"):
                setup_fn({"action": "select_model", "model": step["model"]})
            log(f"[IA] Usa {step['model']} ({step['reason']})")
            return step
        if attempts >= MAX_ATTEMPTS:
            log(f"[IA] Onboarding abandonado tras {attempts} intentos")
            return {"action": "skip", "reason": "demasiados intentos"}
        attempts += 1
        try:
            log(f"[IA] Onboarding: {action} {step.get('model', '')} ({step['reason']})")
            if action == "start":
                setup_fn({"action": "start_ollama"})
            elif action == "install":
                setup_fn({"action": "install_ollama"})
            elif action == "pull":
                setup_fn({"action": "install_model", "model": step["model"]})
        except Exception as exc:   # se reintenta más tarde; el nodo sigue trabajando
            log(f"[IA] Onboarding falló ({action}): {str(exc)[:300]}")
            sleep(RETRY_SECONDS)
    return step
