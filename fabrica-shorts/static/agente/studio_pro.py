"""Estudio de render profesional para GÉNESIS (se ejecuta dentro de Blender).

Coloca cualquier modelo descargado (glTF/GLB/OBJ/FBX) en un plató con iluminación de fotógrafo:
HDRI de ambiente, luz principal suave, luz de recorte para separarlo del fondo, suelo que recoge
sombras, cámara con objetivo de retrato encuadrada sobre el modelo, enfoque con profundidad de campo,
color AgX y eliminación de ruido. Pensado para CPU (Kali y PS4): pocas muestras + denoise.

Uso:
  blender -b --factory-startup -P studio_pro.py -- modelo.gltf salida.png [params.json]
params.json (todo opcional): hdri (ruta .hdr/.exr), hdri_fuerza, ancho, alto, muestras,
  angulo (grados alrededor del modelo), altura_camara (0-1 de la altura del modelo),
  fondo ("hdri" | "#RRGGBB"), lente_mm, desenfoque (f-stop, 0 = sin desenfoque).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

DEFAULTS = {"hdri": "", "hdri_fuerza": 1.0, "ancho": 540, "alto": 960, "muestras": 48, "angulo": 30,
            "altura_camara": 0.55, "fondo": "hdri", "lente_mm": 70, "desenfoque": 2.8}
MAX_SIDE = 2160
MAX_SAMPLES = 512


def clean_params(raw: dict) -> dict:
    p = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = raw.get(key)
        if isinstance(default, str) and isinstance(value, str):
            p[key] = value
        elif isinstance(default, (int, float)) and isinstance(value, (int, float)) and not isinstance(value, bool):
            p[key] = type(default)(value)
    if p["fondo"] != "hdri" and not (len(p["fondo"]) == 7 and p["fondo"].startswith("#")):
        p["fondo"] = "hdri"
    p["ancho"] = max(64, min(int(p["ancho"]), MAX_SIDE))
    p["alto"] = max(64, min(int(p["alto"]), MAX_SIDE))
    p["muestras"] = max(8, min(int(p["muestras"]), MAX_SAMPLES))
    p["lente_mm"] = max(18, min(float(p["lente_mm"]), 200))
    p["altura_camara"] = max(0.0, min(float(p["altura_camara"]), 1.5))
    return p


def import_model(path: Path):
    ext = path.suffix.lower()
    before = set(bpy.data.objects)
    if ext in (".gltf", ".glb"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise SystemExit(f"Formato no soportado: {ext}")
    return [o for o in bpy.data.objects if o not in before]


def bounds(objs) -> tuple[Vector, Vector]:
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        if o.type != "MESH":
            continue
        ev = o.evaluated_get(dg)
        mesh = ev.to_mesh()
        pts += [ev.matrix_world @ v.co for v in mesh.vertices]
        ev.to_mesh_clear()
    if not pts:
        raise SystemExit("El modelo no tiene mallas.")
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


def normalize(objs) -> tuple[Vector, Vector]:
    """Pone el modelo de pie sobre el suelo, centrado y a una altura de unos 2 m de encuadre."""
    roots = [o for o in objs if o.parent is None]
    lo, hi = bounds(objs)
    size = max(hi - lo)
    scale = 2.0 / size if size > 0 else 1.0
    centre = (lo + hi) / 2
    for o in roots:
        o.location = (o.location - Vector((centre.x, centre.y, lo.z))) * scale
        o.scale = o.scale * scale
    bpy.context.view_layer.update()
    return bounds(objs)


def world(p: dict):
    w = bpy.context.scene.world or bpy.data.worlds.new("mundo")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = float(p["hdri_fuerza"])
    if p["hdri"] and Path(p["hdri"]).is_file():
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(p["hdri"])
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    else:
        bg.inputs["Color"].default_value = (0.6, 0.62, 0.66, 1)
    if p["fondo"] != "hdri":                       # color liso para la cámara, el HDRI sigue iluminando
        mix = nt.nodes.new("ShaderNodeMixShader")
        lp = nt.nodes.new("ShaderNodeLightPath")
        flat = nt.nodes.new("ShaderNodeBackground")
        h = p["fondo"].lstrip("#")
        flat.inputs["Color"].default_value = tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (1,)
        nt.links.new(bg.outputs[0], mix.inputs[1])
        nt.links.new(flat.outputs[0], mix.inputs[2])
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    else:
        nt.links.new(bg.outputs[0], out.inputs["Surface"])


def area_light(name, loc, target, power, size, color=(1, 1, 1)):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.size, data.color = power, size, color
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return obj


def stage(lo: Vector, hi: Vector, p: dict):
    h = hi.z - lo.z
    target = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z + h * 0.5))
    # suelo que solo recoge sombras: el modelo «se apoya» en el fondo
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, lo.z))
    floor = bpy.context.active_object
    floor.is_shadow_catcher = True
    # luz principal suave (45° delante-lado), relleno suave y luz de recorte por detrás
    key = area_light("principal", (2.6, -3.2, h * 1.6), target, 450, 2.5, (1.0, 0.96, 0.9))
    area_light("relleno", (-3.0, -2.2, h * 0.9), target, 120, 3.5, (0.9, 0.95, 1.0))
    area_light("recorte", (-1.2, 3.0, h * 1.8), target, 380, 1.5)
    # cámara de retrato
    cam_data = bpy.data.cameras.new("camara")
    cam_data.lens = p["lente_mm"]
    cam = bpy.data.objects.new("camara", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    ang = math.radians(p["angulo"])
    aspect = p["ancho"] / p["alto"]
    sensor = 36.0
    if aspect < 1:      # retrato: el sensor manda en vertical
        vfov = 2 * math.atan(sensor / 2 / p["lente_mm"])
        hfov = 2 * math.atan(math.tan(vfov / 2) * aspect)
    else:
        hfov = 2 * math.atan(sensor / 2 / p["lente_mm"])
        vfov = 2 * math.atan(math.tan(hfov / 2) / aspect)
    width = math.hypot(hi.x - lo.x, hi.y - lo.y)          # lo más ancho que puede verse desde cualquier ángulo
    margin = 1.2
    dist = max(h * margin / 2 / math.tan(vfov / 2), width * margin / 2 / math.tan(hfov / 2)) + width / 2
    cam_h = lo.z + h * p["altura_camara"]
    cam.location = (target.x + math.sin(ang) * dist, target.y - math.cos(ang) * dist, cam_h)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.sensor_fit = "VERTICAL" if aspect < 1 else "HORIZONTAL"
    if p["desenfoque"] > 0:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_distance = (target - cam.location).length
        cam_data.dof.aperture_fstop = float(p["desenfoque"])
    return key


def render_settings(out: Path, p: dict):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = p["muestras"]
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.render.film_transparent = False
    sc.render.resolution_x, sc.render.resolution_y = p["ancho"], p["alto"]
    sc.render.resolution_percentage = 100
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = str(out)


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) < 2:
        raise SystemExit("Uso: -- modelo salida.png [params.json]")
    model, out = Path(args[0]).resolve(), Path(args[1]).resolve()
    p = clean_params(json.loads(Path(args[2]).read_text()) if len(args) > 2 else {})
    bpy.ops.wm.read_factory_settings(use_empty=True)
    objs = import_model(model)
    lo, hi = normalize(objs)
    world(p)
    stage(lo, hi, p)
    render_settings(out, p)
    bpy.ops.render.render(write_still=True)
    print(f"[STUDIO_PRO] OK {out}", flush=True)


if __name__ == "__main__":
    main()
