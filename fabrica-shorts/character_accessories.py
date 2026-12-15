"""Accesorios 3D sencillos que se ponen encima de un personaje del kit (se ejecuta dentro de Blender).

Sirve para acercar un personaje del kit a un diseño concreto sin tener un modelo propio: orejas, hocico y
cola de animal, gorra, gafas de sol, cadena con colgante y aros. Las piezas se miden sobre la cabeza real
del personaje y se pegan a sus huesos, así siguen la pose. Es una aproximación: no sustituye a un modelo
hecho a medida.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

ITEMS = ("orejas_rata", "hocico_rata", "cola_rata", "gorra", "gorra_atras", "gafas", "cadena", "aros")
COLOR_KEYS = ("gorra", "gafas", "orejas", "cola")
GOLD = "#D4A017"


def rgba(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in srgb) + (1.0,)


def material(name: str, color: str, metal: float = 0.0, rough: float = 0.6):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = rgba(color)
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = rough
    return mat


def bone(arm, *names):
    for name in names:
        pb = arm.pose.bones.get(name) if arm else None
        if pb:
            return pb
    return None


def head_box(arm):
    """Caja de la cabeza: vértices por encima de la base del hueso de la cabeza."""
    pb = bone(arm, "Head", "head", "mixamorig:Head")
    base = (arm.matrix_world @ pb.head).z if pb else None
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or not o.visible_get():
            continue
        ev = o.evaluated_get(dg)
        mesh = ev.to_mesh()
        pts += [ev.matrix_world @ v.co for v in mesh.vertices]
        ev.to_mesh_clear()
    if not pts:
        return None
    top = max(p.z for p in pts)
    if base is None:
        base = top - (top - min(p.z for p in pts)) * 0.3
    head = [p for p in pts if p.z >= base + (top - base) * 0.15]
    lo = Vector([min(p[i] for p in head) for i in range(3)])
    hi = Vector([max(p[i] for p in head) for i in range(3)])
    return lo, hi, pb


def attach(obj, arm, pb):
    """Pega la pieza al hueso sin moverla, para que siga la pose."""
    world = obj.matrix_world.copy()
    if arm and pb:
        obj.parent, obj.parent_type, obj.parent_bone = arm, "BONE", pb.name
        bpy.context.view_layer.update()
        obj.matrix_world = world


def add(kind: str, name: str, mat, loc, scale=(1, 1, 1), rot=(0, 0, 0), **kw):
    getattr(bpy.ops.mesh, f"primitive_{kind}_add")(location=loc, rotation=rot, **kw)
    obj = bpy.context.active_object
    obj.name, obj.scale = name, scale
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    bpy.context.view_layer.update()   # la matriz del mundo con la escala nueva, antes de pegarla al hueso
    return obj


def ears(c, r, mat_out, mat_in, arm, pb):
    for side in (-1, 1):
        loc = Vector((c.x + side * r.x * 0.95, c.y + r.y * 0.1, c.z + r.z * 0.75))
        tilt = (math.radians(90), math.radians(side * 25), 0)
        o = add("uv_sphere", "oreja", mat_out, loc, (r.x * 0.55, r.x * 0.55, r.x * 0.1), tilt, segments=24, ring_count=12)
        i = add("uv_sphere", "oreja_dentro", mat_in, loc + Vector((0, -r.y * 0.07, 0)),
                (r.x * 0.42, r.x * 0.42, r.x * 0.06), tilt, segments=24, ring_count=12)
        attach(o, arm, pb), attach(i, arm, pb)


def snout(c, r, mat_fur, mat_nose, arm, pb):
    front = c.y - r.y
    s = add("uv_sphere", "hocico", mat_fur, (c.x, front - r.y * 0.2, c.z - r.z * 0.3),
            (r.x * 0.38, r.y * 0.55, r.z * 0.28), segments=24, ring_count=12)
    n = add("uv_sphere", "nariz", mat_nose, (c.x, front - r.y * 0.72, c.z - r.z * 0.22),
            (r.x * 0.13, r.x * 0.1, r.x * 0.1), segments=16, ring_count=8)
    attach(s, arm, pb), attach(n, arm, pb)


def tail(arm, mat):
    hips = bone(arm, "Hips", "hips", "Pelvis", "mixamorig:Hips")
    root = (arm.matrix_world @ hips.head) if hips else Vector((0, 0.1, 0.5))
    curve = bpy.data.curves.new("cola", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", 0.025, 4
    spline = curve.splines.new("BEZIER")
    pts = [root + Vector((0, 0.18, -0.05)), Vector((root.x + 0.15, root.y + 0.45, root.z * 0.35)),
           Vector((root.x + 0.45, root.y + 0.35, 0.03)), Vector((root.x + 0.7, root.y - 0.05, 0.03))]
    spline.bezier_points.add(len(pts) - 1)
    for bp, co in zip(spline.bezier_points, pts):
        bp.co, bp.handle_left_type, bp.handle_right_type = co, "AUTO", "AUTO"
    spline.bezier_points[-1].radius = 0.25
    obj = bpy.data.objects.new("cola", curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bpy.context.view_layer.update()
    attach(obj, arm, hips)


def cap(c, r, mat, backwards, arm, pb):
    crown = add("uv_sphere", "gorra", mat, (c.x, c.y, c.z + r.z * 0.35), (r.x * 1.04, r.y * 1.04, r.z * 0.75),
                segments=32, ring_count=16)
    bpy.context.view_layer.objects.active = crown
    bpy.ops.object.mode_set(mode="EDIT")   # solo la mitad de arriba: una gorra, no un casco
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
    for v in crown.data.vertices:
        v.select = v.co.z < -0.05
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.delete(type="VERT")
    bpy.ops.object.mode_set(mode="OBJECT")
    side = 1 if backwards else -1
    brim = add("cylinder", "visera", mat, (c.x, c.y + side * r.y * 1.15, c.z + r.z * 0.35),
               (r.x * 0.75, r.y * 0.6, 0.012), vertices=32)
    attach(crown, arm, pb), attach(brim, arm, pb)


def glasses(c, r, mat_lens, mat_frame, arm, pb):
    y, z = c.y - r.y * 1.02, c.z + r.z * 0.05
    for side in (-1, 1):
        lens = add("cylinder", "cristal", mat_lens, (c.x + side * r.x * 0.42, y, z), (r.x * 0.36, r.x * 0.3, 0.015),
                   (math.radians(90), 0, 0), vertices=32)
        attach(lens, arm, pb)
    bridge = add("cube", "puente", mat_frame, (c.x, y, z + r.x * 0.08), (r.x * 0.1, 0.012, 0.012))
    bar = add("cube", "patilla", mat_frame, (c.x, c.y, z + r.x * 0.12), (r.x * 1.02, r.y * 1.0, 0.012))
    attach(bridge, arm, pb), attach(bar, arm, pb)


def chain(arm, c, r, mat, with_pendant):
    neck = bone(arm, "Neck", "neck", "mixamorig:Neck")
    chest = bone(arm, "Torso", "Chest", "chest", "Spine1", "mixamorig:Spine2") or neck
    z = (arm.matrix_world @ neck.head).z if neck else c.z - r.z
    o = add("torus", "cadena", mat, (c.x, c.y - r.y * 0.25, z - 0.03), (1, 1, 1), (math.radians(-25), 0, 0),
            major_radius=r.x * 0.62, minor_radius=0.022, major_segments=48, minor_segments=8)
    attach(o, arm, chest)
    if with_pendant:
        p = add("cube", "colgante", mat, (c.x, c.y - r.y * 0.9, z - r.x * 0.62), (0.07, 0.015, 0.08))
        attach(p, arm, chest)


def hoops(c, r, mat, arm, pb):
    for side in (-1, 1):
        o = add("torus", "aro", mat, (c.x + side * r.x * 1.02, c.y, c.z - r.z * 0.45), (1, 1, 1),
                (0, math.radians(90), 0), major_radius=r.x * 0.28, minor_radius=0.014, major_segments=40, minor_segments=8)
        attach(o, arm, pb)


def apply(arm, items, colors: dict | None = None):
    """items: lista de ITEMS. colors: gorra, gafas, orejas y cola en #RRGGBB."""
    items = [i for i in (items or []) if i in ITEMS]
    if not items:
        return
    box = head_box(arm)
    if not box:
        return
    lo, hi, pb = box
    c, r = (lo + hi) / 2, (hi - lo) / 2
    col = {k: v for k, v in (colors or {}).items() if k in COLOR_KEYS}
    fur = material("pelaje_extra", col.get("orejas", "#8A6A50"))
    pink = material("rosa", col.get("cola", "#E8A0A0"), rough=0.5)
    gold = material("oro", GOLD, metal=1.0, rough=0.25)
    if "orejas_rata" in items:
        ears(c, r, fur, pink, arm, pb)
    if "hocico_rata" in items:
        snout(c, r, fur, pink, arm, pb)
    if "cola_rata" in items:
        tail(arm, pink)
    if "gorra" in items or "gorra_atras" in items:
        cap(c, r, material("gorra", col.get("gorra", "#111111")), "gorra_atras" in items, arm, pb)
    if "gafas" in items:
        glasses(c, r, material("cristal", col.get("gafas", "#1E3FD0"), metal=0.9, rough=0.05),
                material("montura", "#111111", metal=0.5, rough=0.3), arm, pb)
    if "cadena" in items:
        chain(arm, c, r, gold, True)
    if "aros" in items:
        hoops(c, r, gold, arm, pb)
    bpy.context.view_layer.update()
