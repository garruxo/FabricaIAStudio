"""Impresión y fabricación 3D en un nodo: impresoras normales (CUPS), impresoras 3D (OctoPrint),
laminado de modelos (PrusaSlicer) y render de modelos 3D (Blender).

Todo se detecta en la máquina donde corre el agente: si no hay impresora, OctoPrint, laminador o
Blender, el nodo no anuncia esa capacidad y el máster no le manda esos trabajos.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import requests

FABRICATION_KINDS = ("print_doc", "print_3d", "slice_3d", "render_3d")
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
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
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
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"; scene.display.shading.color_type = "MATERIAL"
scene.render.resolution_x = scene.render.resolution_y = 900
scene.render.film_transparent = True
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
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


def discover() -> dict:
    """Lo que este nodo puede fabricar o imprimir ahora mismo."""
    octo = octoprint_status()
    return {"cups": cups_printers(), "octoprint": octo, "slicer": bool(_slicer()),
            "slicer_profile": bool(SLICER_PROFILE and Path(SLICER_PROFILE).is_file()),
            "blender": bool(shutil.which("blender"))}


def tools_for(info: dict) -> list[str]:
    tools = []
    if info["cups"]:
        tools.append("lp")
    if info["octoprint"] and info["octoprint"].get("reachable"):
        tools.append("octoprint")
    if info["slicer"]:
        tools.append("prusa-slicer")
    if info["blender"]:
        tools.append("blender")
    return tools


def capabilities(info: dict) -> list[str]:
    tools = set(tools_for(info))
    need = {"print_doc": "lp", "print_3d": "octoprint", "slice_3d": "prusa-slicer", "render_3d": "blender"}
    return [kind for kind, tool in need.items() if tool in tools]


def execute(kind: str, payload: dict, task_id: str, fetch_file, upload_file, work_dir: Path) -> dict:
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
        state = octoprint_status()
        if not state or not state.get("connected"):
            raise RuntimeError("La impresora 3D no está conectada: " + (state or {}).get("state", "OctoPrint sin configurar"))
        path = fetch_file(file_id, f"{task_id}.gcode", task_id)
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
        command = [slicer, "--export-gcode", "--output", str(gcode)]
        if SLICER_PROFILE and Path(SLICER_PROFILE).is_file():
            command += ["--load", SLICER_PROFILE]
        command.append(str(model))
        done = subprocess.run(command, capture_output=True, text=True, timeout=SLICE_TIMEOUT)
        if done.returncode or not gcode.is_file():
            raise RuntimeError("El laminado falló: " + (done.stderr or done.stdout).strip()[-400:])
        return {"artifact": upload_file(gcode, task_id), "profile": "propio" if "--load" in command else "por defecto de PrusaSlicer"}
    if kind == "render_3d":
        if not shutil.which("blender"):
            raise RuntimeError("No hay Blender instalado en este nodo.")
        if suffix not in {".stl", ".obj"}:
            raise ValueError("El render 3D admite STL u OBJ.")
        model = fetch_file(file_id, f"{task_id}{suffix}", task_id)
        script = work_dir / "render3d.py"
        script.write_text(BLENDER_SCRIPT, encoding="utf-8")
        image = work_dir / f"{task_id}-modelo.png"
        done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(script), "--", str(model), str(image)],
                              capture_output=True, text=True, timeout=RENDER3D_TIMEOUT)
        if done.returncode or not image.is_file():
            raise RuntimeError("Blender no pudo renderizar: " + (done.stderr or done.stdout).strip()[-400:])
        return {"artifact": upload_file(image, task_id)}
    raise ValueError(f"Tarea de fabricación desconocida: {kind}")
