"""Impresión y fabricación 3D en un nodo: impresoras normales (CUPS), impresoras 3D (FlashForge
Adventurer 5M por su API LAN nativa u OctoPrint), laminado (PrusaSlicer), modelos 3D desde texto
(IA + OpenSCAD) y render de modelos 3D (Blender: imagen o vídeo giratorio).

Todo se detecta en la máquina donde corre el agente: si no hay impresora, laminador, OpenSCAD o
Blender, el nodo no anuncia esa capacidad y el máster no le manda esos trabajos.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import requests

FABRICATION_KINDS = ("print_doc", "print_3d", "print_3d_control", "slice_3d", "render_3d", "model_3d")
# FlashForge Adventurer 5M (una boquilla, un color): API HTTP LAN en el puerto 8898.
# Número de serie y «check code» salen en la pantalla de la impresora (Ajustes → Red → modo solo LAN).
FLASHFORGE_IP = os.getenv("FLASHFORGE_IP", "").strip()
FLASHFORGE_PORT = int(os.getenv("FLASHFORGE_PORT", "8898"))
FLASHFORGE_SERIAL = os.getenv("FLASHFORGE_SERIAL", "").strip()
FLASHFORGE_CHECK_CODE = os.getenv("FLASHFORGE_CHECK_CODE", "").strip()
FF_IDLE = {"ready", "completed", "cancel"}
FF_STATES_ES = {"ready": "Lista", "busy": "Ocupada", "heating": "Calentando", "printing": "Imprimiendo",
                "pausing": "Pausando", "paused": "En pausa", "cancel": "Cancelada", "completed": "Terminada",
                "error": "Error", "calibrate_doing": "Calibrando"}
BUILD_MM = (220.0, 220.0, 220.0)      # volumen de impresión de la Adventurer 5M
OPENSCAD_TIMEOUT = float(os.getenv("OPENSCAD_TIMEOUT", "300"))
SCAD_FORBIDDEN = re.compile(r"\b(import|include|use|surface)\s*[(<]")
# Perfil base PLA para la Adventurer 5M (cama 220 mm centrada en 0,0; firmware Klipper de FlashForge).
# Es un punto de partida: la primera impresión debe vigilarse y el perfil afinarse si hace falta.
AD5M_PROFILE = """\
bed_shape = -110x-110,110x-110,110x110,-110x110
max_print_height = 220
nozzle_diameter = 0.4
printer_model =
gcode_flavor = klipper
use_relative_e_distances = 1
retract_length = 0.8
retract_speed = 35
layer_height = 0.2
first_layer_height = 0.25
perimeters = 2
top_solid_layers = 4
bottom_solid_layers = 3
fill_density = 15%
fill_pattern = gyroid
skirts = 1
skirt_distance = 3
filament_diameter = 1.75
filament_type = PLA
filament_density = 1.24
machine_limits_usage = time_estimate_only
machine_max_acceleration_extruding = 10000,10000
machine_max_acceleration_x = 20000,20000
machine_max_acceleration_y = 20000,20000
machine_max_feedrate_x = 600,600
machine_max_feedrate_y = 600,600
default_acceleration = 10000
temperature = 210
first_layer_temperature = 215
bed_temperature = 60
first_layer_bed_temperature = 60
cooling = 1
max_fan_speed = 100
min_fan_speed = 100
perimeter_speed = 150
external_perimeter_speed = 100
infill_speed = 200
travel_speed = 300
first_layer_speed = 40
support_material = 0
start_gcode = M140 S[first_layer_bed_temperature]\\nM104 S[first_layer_temperature]\\nG90\\nM83\\nG28\\nM190 S[first_layer_bed_temperature]\\nM109 S[first_layer_temperature]\\nG1 Z0.3 F600\\nG1 X-105 Y-105 F6000\\nG1 X100 E15 F1500\\nG92 E0
end_gcode = M104 S0\\nM140 S0\\nG91\\nG1 Z5 F600\\nG90\\nG1 X100 Y100 F6000\\nM107\\nM84
"""
PRINT_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt"}
MODEL_EXTENSIONS = {".stl", ".3mf", ".obj"}
OCTOPRINT_URL = os.getenv("OCTOPRINT_URL", "").rstrip("/")
OCTOPRINT_KEY = os.getenv("OCTOPRINT_API_KEY", "").strip()
SLICER_PROFILE = os.getenv("SLICER_PROFILE", "").strip()      # .ini exportado de PrusaSlicer con la impresora
MAX_COPIES = 20
CMD_TIMEOUT = 30
SLICE_TIMEOUT = float(os.getenv("SLICE_TIMEOUT", "1800"))
RENDER3D_TIMEOUT = float(os.getenv("RENDER3D_TIMEOUT", "900"))

BLENDER_SCRIPT = r"""
import bpy, sys, math, mathutils
args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[:2]
frames = int(args[2]) if len(args) > 2 else 1
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = src.lower().rsplit(".", 1)[-1]
if ext == "stl":
    (bpy.ops.wm.stl_import if hasattr(bpy.ops.wm, "stl_import") else bpy.ops.import_mesh.stl)(filepath=src)
elif ext == "obj":
    (bpy.ops.wm.obj_import if hasattr(bpy.ops.wm, "obj_import") else bpy.ops.import_scene.obj)(filepath=src)
else:
    raise SystemExit("Formato no soportado por el render 3D: " + ext)
objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not objs:
    raise SystemExit("El modelo no contiene mallas.")
pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
center, size = (lo + hi) / 2, max((hi - lo).length, 1e-3)
mat = bpy.data.materials.new("pla"); mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.55, 0.45, 1.0, 1)
for o in objs:
    o.data.materials.clear(); o.data.materials.append(mat)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); bpy.context.scene.collection.objects.link(cam)
cam.location = center + mathutils.Vector((size * 1.1, -size * 1.4, size * 0.9))
cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); bpy.context.scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(50), 0, math.radians(30)); sun.data.energy = 4
scene = bpy.context.scene
scene.camera = cam
# Cycles por CPU: funciona en cualquier nodo, también sin GPU con OpenGL moderno (Workbench/EEVEE la exigen).
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 16 if frames <= 1 else 6
scene.cycles.use_denoising = False
scene.world = bpy.data.worlds.new("fondo"); scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.08, 0.08, 0.11, 1)
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.5
scene.render.resolution_x = scene.render.resolution_y = 900
scene.render.filepath = out
if frames <= 1:
    scene.render.film_transparent = True
    bpy.ops.render.render(write_still=True)
else:
    # Vídeo giratorio de 360°: la cámara cuelga de un eje que da una vuelta completa.
    pivot = bpy.data.objects.new("pivot", None); bpy.context.scene.collection.objects.link(pivot)
    pivot.location = center
    cam.parent = pivot; cam.location = cam.location - center
    scene.frame_start, scene.frame_end = 1, frames
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"   # giro a velocidad constante
    pivot.rotation_euler = (0, 0, 0); pivot.keyframe_insert("rotation_euler", frame=1)
    pivot.rotation_euler = (0, 0, 2 * math.pi); pivot.keyframe_insert("rotation_euler", frame=frames + 1)
    scene.render.resolution_x = scene.render.resolution_y = 540
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(animation=True)
"""


def _slicer() -> str:
    return shutil.which("prusa-slicer") or shutil.which("PrusaSlicer") or ""


def cups_printers() -> list[dict]:
    """Impresoras que CUPS tiene configuradas en esta máquina (vacío si CUPS no está en marcha)."""
    if not shutil.which("lpstat"):
        return []
    try:
        names = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=CMD_TIMEOUT).stdout.split()
        default = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, timeout=CMD_TIMEOUT).stdout
        status = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=CMD_TIMEOUT).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for name in names:
        line = next((l for l in status.splitlines() if l.split()[1:2] == [name]), "")
        out.append({"name": name, "default": name in default,
                    "state": "inactiva" if "disabled" in line or "deshabilitad" in line else "lista"})
    return out


def octoprint_status() -> dict | None:
    """Estado real de la impresora 3D vía OctoPrint; None si no está configurado."""
    if not (OCTOPRINT_URL and OCTOPRINT_KEY):
        return None
    try:
        r = requests.get(OCTOPRINT_URL + "/api/printer", headers={"X-Api-Key": OCTOPRINT_KEY}, timeout=5)
        if r.status_code == 409:
            return {"reachable": True, "connected": False, "state": "OctoPrint sin conexión con la impresora"}
        r.raise_for_status()
        data = r.json()
        temps = data.get("temperature", {})
        return {"reachable": True, "connected": True, "state": data.get("state", {}).get("text", "?"),
                "tool_c": (temps.get("tool0") or {}).get("actual"), "bed_c": (temps.get("bed") or {}).get("actual")}
    except (requests.RequestException, ValueError) as exc:
        return {"reachable": False, "connected": False, "state": f"OctoPrint no responde: {type(exc).__name__}"}


def _ff_configured() -> bool:
    return bool(FLASHFORGE_IP and FLASHFORGE_SERIAL and FLASHFORGE_CHECK_CODE)


FF_ENV_FILE = Path(os.getenv("FLASHFORGE_ENV_FILE", str(Path.home() / ".genesis-taller.env")))
FF_RESCAN_EVERY = 300
_ff_last_scan = 0.0


def _ff_serial_at(ip: str) -> str:
    """Número de serie que anuncia una FlashForge por su puerto 8899 (sin clave); "" si no es una."""
    import socket
    try:
        with socket.create_connection((ip, 8899), timeout=0.6) as sock:
            sock.settimeout(1.5)
            sock.sendall(b"~M601 S1\r\n")
            sock.recv(1024)
            sock.sendall(b"~M115\r\n")
            reply = sock.recv(2048).decode("ascii", "ignore")
    except OSError:
        return ""
    found = re.search(r"SN:\s*(\S+)", reply)
    return found.group(1) if found else ""


def _ff_rediscover() -> bool:
    """Si la impresora cambió de IP (router/DHCP), la busca en la red por su número de serie y guarda la nueva."""
    global FLASHFORGE_IP, _ff_last_scan
    import socket
    import time
    from concurrent.futures import ThreadPoolExecutor
    if time.time() - _ff_last_scan < FF_RESCAN_EVERY or FLASHFORGE_IP.count(".") != 3:
        return False
    _ff_last_scan = time.time()
    prefix = FLASHFORGE_IP.rsplit(".", 1)[0]

    def probe(n: int) -> str:
        ip = f"{prefix}.{n}"
        try:
            socket.create_connection((ip, 8899), timeout=0.4).close()
        except OSError:
            return ""
        return ip if _ff_serial_at(ip) == FLASHFORGE_SERIAL else ""
    with ThreadPoolExecutor(64) as pool:
        hit = next((ip for ip in pool.map(probe, range(1, 255)) if ip), "")
    if not hit or hit == FLASHFORGE_IP:
        return False
    FLASHFORGE_IP = hit
    try:
        if FF_ENV_FILE.is_file():
            text = re.sub(r"(?m)^FLASHFORGE_IP=.*$", f"FLASHFORGE_IP={hit}", FF_ENV_FILE.read_text(encoding="utf-8"))
            FF_ENV_FILE.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return True


def _ff_url(path: str) -> str:
    return f"http://{FLASHFORGE_IP}:{FLASHFORGE_PORT}{path}"


def _ff_auth() -> dict:
    return {"serialNumber": FLASHFORGE_SERIAL, "checkCode": FLASHFORGE_CHECK_CODE}


def _ff_reply(response) -> dict:
    """La impresora siempre contesta HTTP 200: el resultado real va en el campo code."""
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("La impresora devolvió una respuesta no válida.")
    if data.get("code") == -2:
        raise RuntimeError("La impresora no está en modo «solo LAN»: actívalo en su pantalla (Ajustes → Red).")
    if data.get("code") != 0:
        raise RuntimeError(f"La impresora rechazó la orden: {data.get('message', 'código ' + str(data.get('code')))}")
    return data


def flashforge_status() -> dict | None:
    """Estado real de la FlashForge Adventurer 5M por su API LAN; None si no está configurada."""
    if not _ff_configured():
        return None
    base = {"driver": "flashforge", "model": "FlashForge Adventurer 5M", "build_mm": list(BUILD_MM)}
    try:
        detail = _ff_reply(requests.post(_ff_url("/detail"), json=_ff_auth(), timeout=5)).get("detail") or {}
    except requests.RequestException as exc:
        if _ff_rediscover():          # cambió de IP: se reintenta en la nueva al momento
            return flashforge_status()
        return {**base, "reachable": False, "connected": False,
                "state": "Apagada o sin red: se reconectará sola al encenderla", "error": type(exc).__name__}
    except RuntimeError as exc:
        needs_code = "code" in str(exc).lower() or "código" in str(exc).lower()
        return {**base, "reachable": True, "connected": False, "needs_code": needs_code,
                "state": ("Necesita nuevo código de acceso (check code): pásalo en el panel o en el chat"
                          if needs_code else str(exc))}
    status = str(detail.get("status") or "?")
    if str(detail.get("pid")) == "36":
        base["model"] = "FlashForge Adventurer 5M Pro"
    return {**base, "reachable": True, "connected": True, "status": status, "idle": status in FF_IDLE,
            "state": FF_STATES_ES.get(status, status), "name": detail.get("name") or "",
            "tool_c": detail.get("rightTemp") or detail.get("leftTemp"), "bed_c": detail.get("platTemp"),
            "progress": round(float(detail.get("printProgress") or 0) * 100, 1),
            "file": detail.get("printFileName") or "", "remaining_s": detail.get("estimatedTime") or 0,
            "layer": detail.get("printLayer"), "layers": detail.get("targetPrintLayer"),
            "filament": detail.get("rightFilamentType") or detail.get("leftFilamentType") or "",
            "camera": detail.get("cameraStreamUrl") or ""}


def flashforge_upload(path: Path, name: str, start: bool) -> dict:
    headers = {**_ff_auth(), "fileSize": str(path.stat().st_size), "printNow": "true" if start else "false",
               "levelingBeforePrint": "true"}
    with path.open("rb") as source:
        _ff_reply(requests.post(_ff_url("/uploadGcode"), headers=headers,
                                files={"gcodeFile": (name, source, "application/octet-stream")}, timeout=600))
    return {"printer": "FlashForge Adventurer 5M", "enviado": name, "started": start}


def printer3d_status() -> dict | None:
    """La impresora 3D de este nodo: la Adventurer 5M nativa si está configurada; si no, OctoPrint."""
    ff = flashforge_status()
    if ff is not None:
        return ff
    octo = octoprint_status()
    return {**octo, "driver": "octoprint", "idle": None} if octo else None


try:
    import fabrication_presets as presets
except ImportError:      # despliegue antiguo sin la biblioteca: se usa el perfil base PLA
    presets = None


def _slice_profile() -> tuple[str, str]:
    """(ruta del perfil, descripción). Sin perfil propio se usa el base de la Adventurer 5M."""
    if SLICER_PROFILE and Path(SLICER_PROFILE).is_file():
        return SLICER_PROFILE, "propio"
    return "", "base Adventurer 5M PLA"


def discover() -> dict:
    """Lo que este nodo puede fabricar o imprimir ahora mismo."""
    printer = printer3d_status()
    # «octoprint» se mantiene por compatibilidad con paneles antiguos: lleva la impresora 3D sea cual sea.
    return {"cups": cups_printers(), "printer_3d": printer, "octoprint": printer, "slicer": bool(_slicer()),
            "slicer_profile": bool(SLICER_PROFILE and Path(SLICER_PROFILE).is_file()),
            "blender": bool(shutil.which("blender")), "openscad": bool(shutil.which("openscad"))}


def tools_for(info: dict) -> list[str]:
    tools = []
    if info["cups"]:
        tools.append("lp")
    printer = info.get("printer_3d") or info.get("octoprint")
    if printer and printer.get("reachable"):
        tools += ["printer3d", "octoprint"]      # «octoprint»: nombre antiguo que aún esperan másteres viejos
    if info["slicer"]:
        tools.append("prusa-slicer")
    if info["blender"]:
        tools.append("blender")
    if info.get("openscad"):
        tools.append("openscad")
    return tools


def capabilities(info: dict) -> list[str]:
    tools = set(tools_for(info))
    need = {"print_doc": "lp", "print_3d": "printer3d", "print_3d_control": "printer3d", "slice_3d": "prusa-slicer",
            "render_3d": "blender", "model_3d": "openscad"}
    return [kind for kind, tool in need.items() if tool in tools]


SCAD_SYSTEM = ("Eres ingeniero de diseño para impresión 3D FDM. Escribe SOLO código OpenSCAD válido, sin markdown "
               "ni explicaciones. Unidades en milímetros. La pieza debe caber en 220x220x220 mm (FlashForge "
               "Adventurer 5M, una boquilla de 0,4 mm, un solo color), apoyarse plana sobre z=0, evitar voladizos "
               "de más de 45 grados, paredes de al menos 1,2 mm y $fn=64 en curvas. Una sola pieza. "
               "No uses import, include, use ni surface. Buenas prácticas: define arriba variables con las "
               "medidas; usa difference() para huecos, hull() para formas redondeadas y minkowski solo si es "
               "imprescindible; deja 0,3 mm de holgura en piezas que encajan; agujeros para tornillo M3 de 3,4 mm; "
               "achaflana o redondea las aristas de la base. Ejemplo de estilo:\n"
               "ancho = 60; fondo = 40; alto = 20; pared = 2;\n$fn = 64;\n"
               "difference() {\n  hull() for (x = [4, ancho - 4], y = [4, fondo - 4]) translate([x, y, 0]) cylinder(r = 4, h = alto);\n"
               "  translate([pared, pared, pared]) cube([ancho - 2*pared, fondo - 2*pared, alto]);\n}")


def _clean_scad(text: str) -> str:
    fenced = re.search(r"```(?:openscad|scad)?\s*\n(.*?)```", text, re.S)
    return (fenced.group(1) if fenced else text).strip()


def stl_size_mm(path: Path) -> list[float]:
    """Tamaño (x, y, z) de un STL ASCII como el que exporta OpenSCAD."""
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    with path.open("r", encoding="utf-8", errors="ignore") as stl:
        for line in stl:
            parts = line.split()
            if len(parts) == 4 and parts[0] == "vertex":
                for i, v in enumerate(map(float, parts[1:])):
                    lo[i], hi[i] = min(lo[i], v), max(hi[i], v)
    if lo[0] == float("inf"):
        raise RuntimeError("El modelo generado está vacío.")
    return [round(h - l, 1) for l, h in zip(lo, hi)]


def model_from_text(prompt: str, ask_llm, work_dir: Path, task_id: str) -> tuple[Path, Path, list[float]]:
    """La IA escribe OpenSCAD y OpenSCAD lo convierte en STL. Un reintento con el error del compilador."""
    request, error = prompt, ""
    for attempt in range(2):
        if error:
            request = f"{prompt}\n\nTu código anterior falló en OpenSCAD con este error; corrígelo:\n{error[-600:]}"
        code = _clean_scad(ask_llm(SCAD_SYSTEM, request))
        if not code or SCAD_FORBIDDEN.search(code):
            error = "El código está vacío o usa import/include/use/surface, que no están permitidos."
            continue
        scad, stl = work_dir / f"{task_id}.scad", work_dir / f"{task_id}.stl"
        scad.write_text(code, encoding="utf-8")
        done = subprocess.run(["openscad", "--export-format", "asciistl", "-o", str(stl), str(scad)],
                              capture_output=True, text=True, timeout=OPENSCAD_TIMEOUT)
        unknown = re.search(r"WARNING: Ignoring unknown (module|function|variable)[^\n]*", done.stderr or "")
        if unknown:      # p. ej. rotateZ(): OpenSCAD lo ignora y la pieza sale mal sin dar error
            error = unknown.group(0) + ". Usa solo funciones estándar de OpenSCAD (rotate, translate, cube, cylinder, hull...)."
            continue
        if done.returncode == 0 and stl.is_file() and stl.stat().st_size > 0:
            size = stl_size_mm(stl)
            if any(s > b for s, b in zip(size, BUILD_MM)):
                error = f"La pieza mide {size} mm y no cabe en 220x220x220 mm. Hazla más pequeña."
                continue
            return scad, stl, size
        error = (done.stderr or done.stdout or "sin detalle").strip()
    raise RuntimeError("No se pudo generar un modelo válido: " + error[-300:])


def control_print(action: str) -> dict:
    """Pausar, reanudar o cancelar la impresión 3D en curso."""
    if action not in {"pause", "continue", "cancel"}:
        raise ValueError("Acción de impresora no válida.")
    if _ff_configured():
        body = {**_ff_auth(), "payload": {"cmd": "jobCtl_cmd", "args": {"jobID": "", "action": action}}}
        _ff_reply(requests.post(_ff_url("/control"), json=body, timeout=10))
    elif OCTOPRINT_URL and OCTOPRINT_KEY:
        body = {"command": "cancel"} if action == "cancel" else {"command": "pause", "action": "pause" if action == "pause" else "resume"}
        requests.post(OCTOPRINT_URL + "/api/job", headers={"X-Api-Key": OCTOPRINT_KEY}, json=body, timeout=10).raise_for_status()
    else:
        raise RuntimeError("Este nodo no tiene impresora 3D configurada.")
    return {"printer_action": action}


BENCH_SCENE = r"""
import bpy, math, sys
a = sys.argv[sys.argv.index("--") + 1:]
out, frames, w, h, samples = a[0], int(a[1]), int(a[2]), int(a[3]), int(a[4])
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = "CYCLES"; s.cycles.device = "CPU"; s.cycles.samples = samples; s.cycles.use_denoising = False
s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = w, h, 100
s.frame_start, s.frame_end, s.render.fps = 1, frames, 24
bpy.ops.mesh.primitive_plane_add(size=20)
bpy.ops.mesh.primitive_monkey_add(location=(0, 0, 1)); m = bpy.context.object
bpy.ops.object.shade_smooth(); m.modifiers.new("s", "SUBSURF").levels = 2
mat = bpy.data.materials.new("m"); mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.2, 0.4, 1, 1); m.data.materials.append(mat)
m.rotation_euler = (0, 0, 0); m.keyframe_insert("rotation_euler", frame=1)
m.rotation_euler = (0, 0, math.pi * 2); m.keyframe_insert("rotation_euler", frame=frames)
bpy.ops.object.light_add(type="SUN", location=(4, -4, 8)); bpy.context.object.data.energy = 4
bpy.ops.object.camera_add(location=(0, -6, 2.5), rotation=(math.radians(75), 0, 0)); s.camera = bpy.context.object
wd = bpy.data.worlds.new("w"); s.world = wd; wd.use_nodes = True
wd.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.07, 0.15, 1)
s.render.filepath = out
"""


def _max_temp_c():
    temps = []
    for f in [*Path("/sys/class/hwmon").glob("hwmon*/temp*_input"), *Path("/sys/class/thermal").glob("thermal_zone*/temp")]:
        try:
            temps.append(int(f.read_text().strip()) / 1000)
        except (OSError, ValueError):
            pass
    return max(temps) if temps else None


def blender_bench(payload: dict, work_dir: Path, task_id: str) -> dict:
    """Prueba de animación: escena fija (mono girando), Cycles por CPU. Solo mide; no sube fotogramas."""
    import threading, time
    if not shutil.which("blender"):
        raise RuntimeError("No hay Blender instalado en este nodo.")
    frames = max(1, min(240, int(payload.get("frames", 48))))
    w, h = max(64, min(1920, int(payload.get("width", 640)))), max(64, min(1920, int(payload.get("height", 360))))
    samples = max(1, min(256, int(payload.get("samples", 32))))
    limit = float(os.getenv("PS4_MAX_TEMP_C", "75"))
    out_dir = work_dir / f"{task_id}-bench"
    out_dir.mkdir(parents=True, exist_ok=True)
    script = out_dir / "scene.py"
    script.write_text(BENCH_SCENE, encoding="utf-8")
    temps, stop, hot = [], threading.Event(), {}
    proc = subprocess.Popen(["blender", "-b", "-P", str(script), "-a", "--", str(out_dir / "f_####"),
                             str(frames), str(w), str(h), str(samples)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    def watch():
        while not stop.wait(5):
            t = _max_temp_c()
            if t is not None:
                temps.append(t)
                if t >= limit:
                    hot["c"] = t
                    proc.kill()
                    return
    threading.Thread(target=watch, daemon=True).start()
    start, per_frame, tail = time.time(), [], []
    for line in proc.stdout:
        tail = (tail + [line.rstrip()])[-6:]
        found = re.search(r"Time: (\d+):(\d+(?:\.\d+)?) \(Saving", line)
        if found:
            per_frame.append(round(int(found.group(1)) * 60 + float(found.group(2)), 2))
    proc.wait(timeout=60)
    stop.set()
    total = round(time.time() - start, 1)
    done = len(list(out_dir.glob("f_*.png")))
    shutil.rmtree(out_dir, ignore_errors=True)
    if not done:
        raise RuntimeError("Blender no renderizó ningún fotograma: " + " | ".join(tail)[-400:])
    spf = total / done
    return {"bench": {"frames_done": done, "frames": frames, "resolution": f"{w}x{h}", "samples": samples,
                      "engine": "Cycles CPU", "total_s": total, "s_per_frame": round(spf, 2),
                      "s_per_frame_render": per_frame, "temp_max_c": max(temps, default=None),
                      "thermal_stop_c": hot.get("c"),
                      "estimate_1s_24fps_min": round(spf * 24 / 60, 1), "estimate_10s_24fps_min": round(spf * 240 / 60, 1)}}


CHARACTER_KEYS = {"animacion": str, "fase": float, "colores": dict, "matiz": float, "saturacion": float, "cabeza": float,
                  "ancho": float, "alto": float, "angulo": str, "fondo": str, "color_suelo": str, "suelo": bool,
                  "transparente": bool, "ancho_px": int, "alto_px": int, "muestras": int, "margen": float,
                  "estilo": str, "caida": float, "direccion_caida": str, "accesorios": list,
                  "colores_accesorios": dict}


ACCESSORY_ITEMS = ("orejas_rata", "hocico_rata", "cola_rata", "gorra", "gorra_atras", "gafas", "cadena", "aros")


def character_params(raw: dict) -> dict:
    """Solo las claves conocidas, con su tipo y dentro de límites: el script de Blender no recibe nada más."""
    out = {}
    for key, kind in CHARACTER_KEYS.items():
        if key not in raw:
            continue
        value = raw[key]
        if kind is list:
            out[key] = [str(x) for x in list(value)[:12] if str(x) in ACCESSORY_ITEMS]
            continue
        if kind is dict:
            out[key] = {str(k)[:20]: str(v)[:7] for k, v in dict(value).items() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))}
        elif kind is str:
            out[key] = str(value)[:60]
        else:
            out[key] = kind(value)
    out["ancho_px"] = max(64, min(int(out.get("ancho_px", 360)), 1920))
    out["alto_px"] = max(64, min(int(out.get("alto_px", 640)), 1920))
    out["muestras"] = max(4, min(int(out.get("muestras", 16)), 128))
    if out.get("estilo") not in (None, "cojera", "mayor", "triste", "cansado", "alegre", "enfadado", "sigilo"):
        out.pop("estilo")
    if out.get("direccion_caida") not in (None, "adelante", "atras", "izquierda", "derecha"):
        out.pop("direccion_caida")
    for key, lo, hi in (("caida", 0.0, 1.0), ("cabeza", 0.5, 2.0), ("ancho", 0.5, 2.0), ("alto", 0.5, 2.0), ("fase", 0.0, 1.0), ("matiz", -1.0, 1.0)):
        if key in out:
            out[key] = max(lo, min(float(out[key]), hi))
    return out


def character_render(payload: dict, task_id: str, fetch_file, upload_file, work_dir: Path) -> dict:
    """Personaje 3D del kit (glTF con esqueleto) en una pose y con sus variaciones; imagen fija con Cycles CPU."""
    if not shutil.which("blender"):
        raise RuntimeError("No hay Blender instalado en este nodo.")
    script = Path(__file__).resolve().parent / "character_blender.py"
    if not script.is_file():
        raise RuntimeError("Falta character_blender.py en este nodo; actualiza el agente.")
    if Path(str(payload.get("filename") or "")).suffix.lower() != ".glb":
        raise ValueError("El personaje tiene que llegar en .glb.")
    if not payload.get("file_id"):
        raise ValueError("Falta el archivo del personaje.")
    work_dir.mkdir(parents=True, exist_ok=True)
    model = fetch_file(payload["file_id"], f"{task_id}.glb", task_id)
    params = work_dir / f"{task_id}-personaje.json"
    params.write_text(json.dumps(character_params(dict(payload["character"]))), encoding="utf-8")
    image = work_dir / f"{task_id}-personaje.png"
    done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(script), "--", "render", str(model),
                           str(params), str(image)], capture_output=True, text=True, timeout=RENDER3D_TIMEOUT)
    if done.returncode or not image.is_file():
        raise RuntimeError("Blender no pudo renderizar el personaje: " + (done.stderr or done.stdout).strip()[-400:])
    return {"artifact": upload_file(image, task_id)}


STUDIO_KEYS = {"hdri_fuerza": (int, float), "ancho": int, "alto": int, "muestras": int, "angulo": (int, float),
               "altura_camara": (int, float), "fondo": str, "lente_mm": (int, float), "desenfoque": (int, float)}
STUDIO_MODEL_EXTS = (".glb", ".gltf", ".obj", ".fbx")
STUDIO_MAX_FILES = 200
STUDIO_MAX_BYTES = 600 * 1024 * 1024


def studio_params(raw: dict) -> dict:
    """Solo valores conocidos y del tipo esperado; studio_pro.py vuelve a acotarlos."""
    raw = raw if isinstance(raw, dict) else {}
    return {k: raw[k] for k, t in STUDIO_KEYS.items() if isinstance(raw.get(k), t) and not isinstance(raw.get(k), bool)}


def unpack_bundle(bundle: Path, folder: Path) -> tuple[Path, Path | None]:
    """Descomprime el paquete del estudio sin salirse de la carpeta. Devuelve (modelo, hdri o None)."""
    import zipfile
    folder.mkdir(parents=True, exist_ok=True)
    root = folder.resolve()
    with zipfile.ZipFile(bundle) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > STUDIO_MAX_FILES or sum(i.file_size for i in infos) > STUDIO_MAX_BYTES:
            raise ValueError("El paquete del modelo es demasiado grande.")
        for info in infos:
            target = (root / info.filename).resolve()
            if root not in target.parents:
                raise ValueError("El paquete trae rutas no válidas.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    files = sorted(p for p in root.rglob("*") if p.is_file())
    model = next((p for ext in STUDIO_MODEL_EXTS for p in files if p.suffix.lower() == ext and "hdri" not in p.parts), None)
    hdri = next((p for p in files if p.suffix.lower() in (".hdr", ".exr")), None)
    if not model:
        raise ValueError("El paquete no trae ningún modelo 3D.")
    return model, hdri


def studio_render(payload: dict, task_id: str, fetch_file, upload_file, work_dir: Path) -> dict:
    """Modelo descargado (paquete .zip con su textura y, si viene, un HDRI) en el estudio profesional."""
    if not shutil.which("blender"):
        raise RuntimeError("No hay Blender instalado en este nodo.")
    script = Path(__file__).resolve().parent / "studio_pro.py"
    if not script.is_file():
        raise RuntimeError("Falta studio_pro.py en este nodo; actualiza el agente.")
    if Path(str(payload.get("filename") or "")).suffix.lower() != ".zip" or not payload.get("file_id"):
        raise ValueError("El estudio necesita el modelo empaquetado en .zip.")
    work_dir.mkdir(parents=True, exist_ok=True)
    folder = work_dir / f"{task_id}-estudio"
    try:
        model, hdri = unpack_bundle(fetch_file(payload["file_id"], f"{task_id}.zip", task_id), folder)
        params = studio_params(payload.get("estudio"))
        if hdri:
            params["hdri"] = str(hdri)
        pfile = folder / "params.json"
        pfile.write_text(json.dumps(params), encoding="utf-8")
        image = work_dir / f"{task_id}-estudio.png"
        done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(script), "--", str(model), str(image), str(pfile)],
                              capture_output=True, text=True, timeout=RENDER3D_TIMEOUT)
        if done.returncode or not image.is_file():
            raise RuntimeError("Blender no pudo renderizar en el estudio: " + (done.stderr or done.stdout).strip()[-400:])
        return {"artifact": upload_file(image, task_id)}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def execute(kind: str, payload: dict, task_id: str, fetch_file, upload_file, work_dir: Path, ask_llm=None) -> dict:
    if kind == "print_3d_control":
        return control_print(str(payload.get("control") or ""))
    if kind == "model_3d":
        if not shutil.which("openscad"):
            raise RuntimeError("No hay OpenSCAD instalado en este nodo.")
        if payload.get("library"):
            if presets is None:
                raise RuntimeError("Este nodo no tiene la biblioteca de modelos base; actualiza el agente.")
            code, args = presets.library_args(str(payload["library"]), payload.get("params"))
            work_dir.mkdir(parents=True, exist_ok=True)
            scad, stl = work_dir / f"{payload['library']}.scad", work_dir / f"{payload['library']}.stl"
            scad.write_text(code, encoding="utf-8")
            done = subprocess.run(["openscad", "--export-format", "asciistl", "-o", str(stl), *args, str(scad)],
                                  capture_output=True, text=True, timeout=OPENSCAD_TIMEOUT)
            if done.returncode or not stl.is_file():
                raise RuntimeError("OpenSCAD no pudo generar el modelo: " + (done.stderr or "").strip()[-300:])
            size = stl_size_mm(stl)
            if any(s > b for s, b in zip(size, BUILD_MM)):
                raise ValueError(f"Con esas medidas la pieza ({size} mm) no cabe en 220x220x220 mm.")
            return {"artifact": upload_file(stl, task_id), "source": upload_file(scad, task_id), "size_mm": size}
        if ask_llm is None:
            raise RuntimeError("Este nodo no tiene IA local para diseñar el modelo.")
        prompt = str(payload.get("prompt") or "").strip()
        if len(prompt) < 5:
            raise ValueError("Describe la pieza que quieres imprimir.")
        work_dir.mkdir(parents=True, exist_ok=True)
        scad, stl, size = model_from_text(prompt[:1500], ask_llm, work_dir, task_id)
        return {"artifact": upload_file(stl, task_id), "source": upload_file(scad, task_id), "size_mm": size}
    if kind == "render_3d" and payload.get("bench"):
        return blender_bench(payload, work_dir, task_id)
    if kind == "render_3d" and payload.get("estudio") is not None:
        return studio_render(payload, task_id, fetch_file, upload_file, work_dir)
    if kind == "render_3d" and payload.get("character"):
        return character_render(payload, task_id, fetch_file, upload_file, work_dir)
    file_id, name = payload.get("file_id"), Path(str(payload.get("filename") or "archivo")).name
    if not file_id:
        raise ValueError("Falta el archivo.")
    suffix = Path(name).suffix.lower()
    if kind == "print_doc":
        printer = str(payload.get("printer") or "")
        if printer not in {p["name"] for p in cups_printers()}:
            raise RuntimeError(f"La impresora '{printer}' no está configurada en CUPS de este nodo.")
        if suffix not in PRINT_EXTENSIONS:
            raise ValueError("Solo se imprimen PDF, imágenes o texto.")
        copies = max(1, min(MAX_COPIES, int(payload.get("copies") or 1)))
        path = fetch_file(file_id, f"{task_id}{suffix}", task_id)
        done = subprocess.run(["lp", "-d", printer, "-n", str(copies), "-t", name, str(path)],
                              capture_output=True, text=True, timeout=CMD_TIMEOUT)
        if done.returncode:
            raise RuntimeError("CUPS rechazó el trabajo: " + (done.stderr or done.stdout).strip()[:300])
        return {"printer": printer, "copies": copies, "cups": done.stdout.strip()}
    if kind == "print_3d":
        if suffix != ".gcode":
            raise ValueError("La impresora 3D necesita un archivo .gcode (lamina el modelo primero).")
        state = printer3d_status()
        if not state or not state.get("connected"):
            raise RuntimeError("La impresora 3D no está conectada: " + (state or {}).get("state", "sin configurar"))
        if state.get("idle") is False:
            raise RuntimeError(f"La impresora 3D está ocupada ({state.get('state')}); espera a que termine.")
        path = fetch_file(file_id, f"{task_id}.gcode", task_id)
        if state.get("driver") == "flashforge":
            return flashforge_upload(path, name, bool(payload.get("start", True)))
        with path.open("rb") as source:
            r = requests.post(OCTOPRINT_URL + "/api/files/local", headers={"X-Api-Key": OCTOPRINT_KEY},
                              files={"file": (name, source)},
                              data={"select": "true", "print": "true" if payload.get("start", True) else "false"},
                              timeout=300)
        r.raise_for_status()
        return {"octoprint": "enviado", "started": bool(payload.get("start", True)), "file": name}
    if kind == "slice_3d":
        slicer = _slicer()
        if not slicer:
            raise RuntimeError("No hay PrusaSlicer instalado en este nodo.")
        if suffix not in MODEL_EXTENSIONS:
            raise ValueError("Formatos de modelo: STL, 3MF u OBJ.")
        model = fetch_file(file_id, f"{task_id}{suffix}", task_id)
        gcode = work_dir / f"{Path(name).stem[:60] or task_id}.gcode"
        profile, profile_name = _slice_profile()
        base = Path(profile).read_text(encoding="utf-8", errors="ignore") if profile else AD5M_PROFILE
        if presets is not None:
            values, label = presets.slice_overrides(str(payload.get("material") or "PLA"),
                                                    str(payload.get("quality") or "estandar"),
                                                    int(payload.get("infill") or 0), bool(payload.get("supports")),
                                                    float(payload.get("brim") or 0))
            base = presets.apply_overrides(base, values)
            profile_name = ("perfil propio + " if profile else "Adventurer 5M · ") + label
        profile = str(work_dir / f"{task_id}-perfil.ini")
        Path(profile).write_text(base, encoding="utf-8")
        command = [slicer, "--export-gcode", "--load", profile, "--center", "0,0", "--ensure-on-bed",
                   "--output", str(gcode), str(model)]
        done = subprocess.run(command, capture_output=True, text=True, timeout=SLICE_TIMEOUT)
        if done.returncode or not gcode.is_file():
            raise RuntimeError("El laminado falló: " + (done.stderr or done.stdout).strip()[-400:])
        return {"artifact": upload_file(gcode, task_id), "profile": profile_name}
    if kind == "render_3d":
        if not shutil.which("blender"):
            raise RuntimeError("No hay Blender instalado en este nodo.")
        if suffix not in {".stl", ".obj"}:
            raise ValueError("El render 3D admite STL u OBJ.")
        model = fetch_file(file_id, f"{task_id}{suffix}", task_id)
        script = work_dir / "render3d.py"
        script.write_text(BLENDER_SCRIPT, encoding="utf-8")
        if not payload.get("turntable"):
            image = work_dir / f"{task_id}-modelo.png"
            done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(script), "--", str(model), str(image)],
                                  capture_output=True, text=True, timeout=RENDER3D_TIMEOUT)
            if done.returncode or not image.is_file():
                raise RuntimeError("Blender no pudo renderizar: " + (done.stderr or done.stdout).strip()[-400:])
            return {"artifact": upload_file(image, task_id)}
        # Vídeo giratorio: Blender saca los fotogramas y FFmpeg los monta en MP4 (24 fps, 4 s por vuelta).
        frames_dir = work_dir / f"{task_id}-giro"
        frames_dir.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(script), "--", str(model),
                               str(frames_dir / "f_####"), "96"],
                              capture_output=True, text=True, timeout=RENDER3D_TIMEOUT * 4)
        if done.returncode or not any(frames_dir.glob("f_*.png")):
            raise RuntimeError("Blender no pudo renderizar el giro: " + (done.stderr or done.stdout).strip()[-400:])
        video = work_dir / f"{task_id}-giro.mp4"
        done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "24", "-i", str(frames_dir / "f_%04d.png"),
                               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)],
                              capture_output=True, text=True, timeout=RENDER3D_TIMEOUT)
        shutil.rmtree(frames_dir, ignore_errors=True)
        if done.returncode or not video.is_file():
            raise RuntimeError("FFmpeg no pudo montar el giro: " + (done.stderr or "").strip()[-300:])
        return {"artifact": upload_file(video, task_id)}
    raise ValueError(f"Tarea de fabricación desconocida: {kind}")
