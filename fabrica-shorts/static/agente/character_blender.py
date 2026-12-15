"""Script de Blender para los personajes 3D de GÉNESIS (se ejecuta DENTRO de Blender, no en Python normal).

    blender -b --factory-startup -P character_blender.py -- convert <origen> <salida.glb> <meta.json> <miniatura.png> <altura_m> [texturas_dir] [anim.glb ...]
    blender -b --factory-startup -P character_blender.py -- render <personaje.glb> <params.json> <salida.png>

«convert» prepara un personaje del kit: lo importa (FBX/glTF), le junta las animaciones sueltas, deja nombres de
animación limpios, lo pone de pie en el suelo con la altura pedida, lo exporta a .glb y saca sus datos y una miniatura.
«render» hace una variación: pose de una animación, colores, proporciones, cámara y luz, y lo renderiza con Cycles por
CPU (la única vía que funciona en todos los nodos: sin GPU con OpenGL moderno no hay EEVEE ni Workbench).
"""
import json
import math
import os
import sys

import bpy
import mathutils

SLOTS = {  # palabras de los nombres de material → parte del cuerpo (para cambiar colores por partes)
    "piel": ("skin", "face", "body_skin", "flesh"),
    "pelo": ("hair", "beard", "moustache", "eyebrow"),
    "ropa": ("cloth", "shirt", "jacket", "coat", "dress", "kimono", "suit", "main", "tunic", "robe", "uniform", "top"),
    "pantalon": ("pant", "trouser", "leg", "short", "skirt"),
    "calzado": ("shoe", "boot", "feet", "foot"),
    "metal": ("metal", "gold", "silver", "iron", "armor", "armour", "steel"),
    "detalle": ("belt", "detail", "accent", "brown", "beige", "leather"),
}
HUMANOID_BONES = ("head", "hand", "foot", "arm", "leg", "spine", "hips")


def args():
    return sys.argv[sys.argv.index("--") + 1:]


def clean_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_any(path: str):
    before = set(bpy.data.objects)
    low = path.lower()
    if low.endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=True)
    elif low.endswith((".glb", ".gltf")):
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        raise SystemExit("Formato no soportado: " + path)
    return [o for o in bpy.data.objects if o not in before]


def short_action_name(name: str) -> str:
    return name.split("|")[-1].strip() or name


def fcurve_groups(act):
    """Colecciones de curvas de una acción: Blender 5 usa capas/slots; versiones viejas, act.fcurves."""
    if hasattr(act, "layers"):
        return [bag.fcurves for layer in act.layers for strip in layer.strips for bag in strip.channelbags]
    return [act.fcurves]


def strip_object_channels(act):
    """Los FBX guardan también la posición/escala del objeto entero en cada animación: al poner una pose
    deshacían la escala del personaje. Solo se quedan las curvas de los huesos."""
    for curves in fcurve_groups(act):
        for fc in [fc for fc in curves if not fc.data_path.startswith("pose.bones")]:
            curves.remove(fc)


def tidy_actions(armature):
    """Nombres limpios («Armature|Armature|Walk» → «Walk») y sin duplicados."""
    seen = {}
    for act in list(bpy.data.actions):
        strip_object_channels(act)
        key = short_action_name(act.name)
        if key in seen:
            bpy.data.actions.remove(act)
            continue
        seen[key] = act
        act.name = key
        act.use_fake_user = True
    return sorted(seen)


def stash_actions(armature):
    """Cada acción en una pista NLA del esqueleto, enlazada a su slot: así el exportador glTF las incluye todas,
    también las que venían de archivos de animación aparte (sus slots eran de otro objeto)."""
    if not armature:
        return
    ad = armature.animation_data_create()
    for track in list(ad.nla_tracks):
        ad.nla_tracks.remove(track)
    for act in bpy.data.actions:
        track = ad.nla_tracks.new()
        track.name = act.name
        strip = track.strips.new(act.name, int(act.frame_range[0]), act)
        if hasattr(strip, "action_slot") and not strip.action_slot and len(getattr(act, "slots", [])):
            strip.action_slot = act.slots[0]
        track.mute = True


def merge_animations(armature, anim_files):
    """KayKit guarda las animaciones en archivos aparte con el mismo esqueleto: se importan y se quedan solo las acciones."""
    for path in anim_files:
        new = import_any(path)
        for o in new:
            if o.animation_data and o.animation_data.action:
                o.animation_data.action.use_fake_user = True
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get()]


def armature_of_scene():
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    return max(arms, key=lambda a: len(a.data.bones)) if arms else None


def world_bbox(objs):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        ev = o.evaluated_get(dg)
        pts += [ev.matrix_world @ mathutils.Vector(c) for c in ev.bound_box]
    if not pts:
        return mathutils.Vector((0, 0, 0)), mathutils.Vector((1, 1, 1))
    lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
    hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


def roots():
    return [o for o in bpy.context.scene.objects if o.parent is None]


def drop_helpers():
    """Fuera objetos ocultos o de ayuda (algunos packs traen esferas o cámaras de muestra)."""
    for o in list(bpy.context.scene.objects):
        if o.type in {"CAMERA", "LIGHT"} or o.hide_render or (o.type == "MESH" and not o.visible_get()):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        if o.type == "MESH" and o.name.lower().startswith(("icosphere", "sphere_helper")) and not o.parent:
            bpy.data.objects.remove(o, do_unlink=True)


def set_rest(armature, rest: bool):
    if armature:
        armature.data.pose_position = "REST" if rest else "POSE"
        bpy.context.view_layer.update()


def normalize(height: float):
    """De pie en el suelo (z=0), centrado en x/y y con la altura en metros que dice el catálogo."""
    arm = armature_of_scene()
    set_rest(arm, True)
    lo, hi = world_bbox(meshes())
    size = max(hi.z - lo.z, 1e-4)
    factor = height / size
    pivot = mathutils.Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    for o in roots():
        o.matrix_world = mathutils.Matrix.Translation(-pivot * factor) @ mathutils.Matrix.Scale(factor, 4) @ o.matrix_world
    bpy.context.view_layer.update()
    set_rest(arm, False)


def fix_materials():
    """Algunos FBX llegan con Alpha 0 (el personaje sale invisible en Cycles): opacos salvo que usen textura de alfa."""
    for mat in bpy.data.materials:
        node = principled(mat)
        if node and not node.inputs["Alpha"].is_linked and node.inputs["Alpha"].default_value < 0.05:
            node.inputs["Alpha"].default_value = 1.0


def assign_textures(tex_dir: str, stem: str):
    """Los FBX de Quaternius pierden la textura al importarse: se busca <modelo>_Texture.png (o el nombre del
    material) en la carpeta Textures del pack y se conecta al color base."""
    if not tex_dir or not os.path.isdir(tex_dir):
        return
    files = {f.lower(): os.path.join(tex_dir, f) for f in os.listdir(tex_dir) if f.lower().endswith((".png", ".jpg"))}
    for mat in bpy.data.materials:
        node = principled(mat)
        if not node or node.inputs["Base Color"].is_linked:
            continue
        want = [f"{stem}_texture.png".lower(), f"{mat.name}.png".lower(), f"{mat.name}_texture.png".lower()]
        path = next((files[w] for w in want if w in files), None)
        if not path:
            continue
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(path, check_existing=True)
        tex.image.pack()
        mat.node_tree.links.new(tex.outputs["Color"], node.inputs["Base Color"])


def material_slots():
    out = {}
    for mat in bpy.data.materials:
        name = mat.name.lower()
        for slot, words in SLOTS.items():
            if any(w in name for w in words):
                out.setdefault(slot, []).append(mat.name)
                break
    return out


def textured(mat) -> bool:
    return bool(mat.use_nodes and any(n.type == "TEX_IMAGE" and n.image for n in mat.node_tree.nodes))


def describe(armature, actions, height):
    bones = [b.name for b in armature.data.bones] if armature else []
    low = " ".join(bones).lower()
    return {
        "altura_m": round(height, 3),
        "rig": {"huesos": len(bones), "humanoide": sum(w in low for w in HUMANOID_BONES) >= 5,
                "cabeza": next((b for b in bones if "head" in b.lower() and not b.lower().endswith("_end")), None),
                "nombres": bones[:80]},
        "animaciones": actions,
        "materiales": sorted({m.name for o in meshes() for m in o.data.materials if m}),
        "partes_color": material_slots(),
        "texturas": any(textured(m) for m in bpy.data.materials),
        "mallas": len(meshes()),
    }


# ── Variación y render ──────────────────────────────────────────────────
def hex_rgb(value):
    v = str(value).lstrip("#")
    if len(v) != 6:
        raise ValueError("Color no válido: " + str(value))
    srgb = [int(v[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb] + [1.0]


def principled(mat):
    if not mat.use_nodes:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def recolor(colors: dict, hue: float, saturation: float):
    slots = material_slots()
    for slot, value in (colors or {}).items():
        for name in slots.get(slot, []):
            node = principled(bpy.data.materials[name])
            if node and not node.inputs["Base Color"].is_linked:
                node.inputs["Base Color"].default_value = hex_rgb(value)
    if not hue and saturation == 1.0:
        return
    for mat in bpy.data.materials:
        node = principled(mat)
        if not node:
            continue
        tree, base = mat.node_tree, node.inputs["Base Color"]
        hsv = tree.nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Hue"].default_value = (0.5 + hue) % 1.0
        hsv.inputs["Saturation"].default_value = saturation
        if base.is_linked:
            src = base.links[0].from_socket
            tree.links.new(src, hsv.inputs["Color"])
        else:
            hsv.inputs["Color"].default_value = base.default_value
        tree.links.new(hsv.outputs["Color"], base)


def pose(armature, action_name: str, phase: float):
    if not armature or not action_name:
        return
    act = bpy.data.actions.get(action_name)
    if not act:
        return
    ad = armature.animation_data_create()
    for track in ad.nla_tracks:
        track.mute = True
    ad.action = act
    if hasattr(armature.animation_data, "action_slot") and not armature.animation_data.action_slot:
        slots = getattr(act, "slots", [])
        if len(slots):
            armature.animation_data.action_slot = slots[0]
    start, end = act.frame_range
    bpy.context.scene.frame_set(int(round(start + (end - start) * max(0.0, min(1.0, phase)))))


def proportions(armature, p: dict):
    width, tall = float(p.get("ancho", 1.0)), float(p.get("alto", 1.0))
    for o in roots():
        o.scale = (o.scale.x * width, o.scale.y * width, o.scale.z * tall)
    head = float(p.get("cabeza", 1.0))
    if armature and head != 1.0:
        name = next((b.name for b in armature.data.bones if "head" in b.name.lower() and not b.name.lower().endswith("_end")), None)
        if name:
            armature.pose.bones[name].scale = (head, head, head)
    bpy.context.view_layer.update()


def stage(p: dict, res: tuple[int, int], samples: int):
    scene = bpy.context.scene
    lo, hi = world_bbox(meshes())
    center, height = (lo + hi) / 2, max(hi.z - lo.z, 0.1)
    angle = {"frente": 0, "tres_cuartos": 35, "perfil": 90, "espalda": 180}.get(p.get("angulo", "tres_cuartos"), 35)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    cam.data.lens = 50
    cam.data.sensor_fit = "VERTICAL"
    depth = max(hi.x - lo.x, hi.y - lo.y)
    span = max(height, depth * res[1] / res[0]) * float(p.get("margen", 1.18))
    dist = span / (2 * math.tan(cam.data.angle_y / 2)) + depth / 2
    rad = math.radians(angle)
    # De pie: cámara casi a la altura del personaje (como siempre). Tumbado (caída): algo más alta, para ver el suelo.
    lift = height * 0.12 if depth <= height else max(height * 0.12, depth * 0.7)
    cam.location = center + mathutils.Vector((dist * math.sin(rad), -dist * math.cos(rad), lift))
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    for name, kind, energy, rot in (("clave", "SUN", 3.5, (50, 0, 35)), ("relleno", "SUN", 1.2, (65, 0, -60)),
                                    ("contra", "SUN", 2.0, (120, 0, 180))):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, kind))
        light.data.energy = energy
        light.rotation_euler = [math.radians(a) for a in rot]
        scene.collection.objects.link(light)
    scene.world = bpy.data.worlds.new("fondo")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = hex_rgb(p.get("fondo", "#1d2030"))
    bg.inputs["Strength"].default_value = 0.9
    if p.get("suelo", True):
        bpy.ops.mesh.primitive_plane_add(size=height * 8 if depth <= height else depth * 30, location=(center.x, center.y, lo.z))
        floor = bpy.context.active_object
        mat = bpy.data.materials.new("suelo")
        mat.use_nodes = True
        principled(mat).inputs["Base Color"].default_value = hex_rgb(p.get("color_suelo", "#3a3f55"))
        floor.data.materials.append(mat)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = bool(p.get("denoise", True))
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = bool(p.get("transparente", False))
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"


def render_to(path: str):
    scene = bpy.context.scene
    scene.render.filepath = os.path.abspath(path)
    try:
        bpy.ops.render.render(write_still=True)
    except RuntimeError as exc:
        if "denois" not in str(exc).lower():
            raise
        scene.cycles.use_denoising = False   # sin denoiser compatible con la CPU: se renderiza igual
        bpy.ops.render.render(write_still=True)


def cmd_convert(a):
    src, out_glb, out_meta, out_png, height = a[:5]
    tex_dir = a[5] if len(a) > 5 and a[5] != "-" else ""
    clean_scene()
    import_any(src)
    if tex_dir:
        bpy.ops.file.find_missing_files(directory=tex_dir)
        assign_textures(tex_dir, os.path.splitext(os.path.basename(src))[0])
    drop_helpers()
    fix_materials()
    arm = armature_of_scene()
    merge_animations(arm, a[6:])
    actions = tidy_actions(arm)
    normalize(float(height))
    for o in bpy.context.scene.objects:
        if o.animation_data:
            o.animation_data.action = None
    stash_actions(arm)
    bpy.ops.export_scene.gltf(filepath=out_glb, export_format="GLB", export_animations=True,
                              export_animation_mode="ACTIONS", export_apply=False)
    meta = describe(arm, actions, float(height))
    with open(out_meta, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    idle = next((x for x in actions if x.lower() in {"idle", "idle_a", "idle_neutral"}), next((x for x in actions if "idle" in x.lower()), ""))
    pose(arm, idle, 0.0)
    stage({"angulo": "tres_cuartos", "suelo": False, "fondo": "#2a2d3e", "denoise": True}, (256, 256), 12)
    render_to(out_png)


def load_acting():
    """character_acting.py viaja junto a este script; si falta (agente antiguo), se renderiza sin actuación."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import character_acting
        return character_acting
    except ImportError as exc:
        print("Sin actuación:", exc)
        return None


def load_accessories():
    """character_accessories.py viaja junto a este script; si falta (agente antiguo), se renderiza sin accesorios."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import character_accessories
        return character_accessories
    except ImportError as exc:
        print("Sin accesorios:", exc)
        return None


def cmd_render(a):
    src, params_path, out_png = a[:3]
    with open(params_path, encoding="utf-8") as f:
        p = json.load(f)
    clean_scene()
    import_any(src)
    arm = armature_of_scene()
    fix_materials()
    for o in bpy.context.scene.objects:
        if o.animation_data:
            o.animation_data.action = None
    recolor(p.get("colores") or {}, float(p.get("matiz", 0.0)), float(p.get("saturacion", 1.0)))
    pose(arm, p.get("animacion", ""), float(p.get("fase", 0.35)))
    acting = load_acting() if (p.get("estilo") or "caida" in p) else None
    if acting and arm and p.get("estilo") in acting.STYLES:
        base = acting.walk_action(arm)
        if base:   # andar con carácter (cojera, mayor, triste…) a partir del andar del propio rig
            pose(arm, acting.bake_style(arm, base, p["estilo"]), float(p.get("fase", 0.35)))
    proportions(arm, p)
    extras = load_accessories() if p.get("accesorios") else None
    if extras:   # piezas sencillas (orejas, gorra, gafas, cadena…) pegadas a los huesos para que sigan la pose
        extras.apply(arm, p.get("accesorios"), p.get("colores_accesorios"))
    if acting and "caida" in p:   # caída con peso: pivota sobre los pies, reflejos y reposo en el suelo
        acting.fall(arm, roots(), float(p["caida"]), str(p.get("direccion_caida", "adelante")))
    w, h = int(p.get("ancho_px", 360)), int(p.get("alto_px", 640))
    stage(p, (max(64, min(w, 1920)), max(64, min(h, 1920))), max(4, min(int(p.get("muestras", 16)), 128)))
    render_to(out_png)


if __name__ == "__main__":
    a = args()
    {"convert": cmd_convert, "render": cmd_render}[a[0]](a[1:])
