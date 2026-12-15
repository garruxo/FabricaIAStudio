"""Actuación de personajes (se ejecuta dentro de Blender, junto a character_blender.py).

Convierte una animación de andar o correr del kit en otra con CARÁCTER (cojera, persona mayor, tristeza,
alegría, cansancio, enfado, sigilo) y hace caer a un personaje o animal con timing de gravedad.

Cómo funciona el andar con estilo, para que los agentes lo entiendan y lo amplíen:
  1. Se busca en qué momento del ciclo el pie izquierdo va más adelantado (fase 0 = apoyo del pie izquierdo).
  2. Se re-muestrea el ciclo original con el tiempo deformado (timing asimétrico: el cojo pasa menos tiempo
     sobre la pierna mala) y estirado (los mayores y los tristes tardan más).
  3. Sobre cada muestra se suman giros por hueso, en ejes del personaje (adelante, lado, arriba), con una
     onda según la fase: constante, apoyo de un pie, o rebote dos veces por ciclo.
  4. Se graba como acción nueva («Walk_cojera»), que luego se posa o se renderiza como cualquier otra.
Guía con la teoría: BLENDER_AGENTES.md §7.3.
"""
from __future__ import annotations

import math
import re

import bpy
from mathutils import Matrix, Quaternion, Vector

AXES = {"adelante": Vector((0, -1, 0)), "lado": Vector((1, 0, 0)), "arriba": Vector((0, 0, 1))}
ROLES = {   # patrones de nombre de hueso (en minúsculas) para los rigs del kit
    "cadera": r"^(hips|pelvis|hip)$", "columna": r"^(spine|abdomen)$", "pecho": r"^(chest|torso|spine1|spine\.001)$",
    "cuello": r"^neck$", "cabeza": r"^head$",
    "muslo_i": r"^(upper_?leg|thigh)[._]?l$", "muslo_d": r"^(upper_?leg|thigh)[._]?r$",
    "rodilla_i": r"^(lower_?leg|shin|calf)[._]?l$", "rodilla_d": r"^(lower_?leg|shin|calf)[._]?r$",
    "pie_i": r"^foot[._]?l$", "pie_d": r"^foot[._]?r$",
    "hombro_i": r"^shoulder[._]?l$", "hombro_d": r"^shoulder[._]?r$",
    "brazo_i": r"^upper_?arm[._]?l$", "brazo_d": r"^upper_?arm[._]?r$",
}


def wave(kind: str, p: float) -> float:
    """Formas de onda sobre la fase del ciclo (0 = apoyo del pie izquierdo, 0.5 = apoyo del derecho)."""
    s = math.sin(2 * math.pi * p)
    return {"fijo": 1.0, "apoyo_i": max(0.0, s), "apoyo_d": max(0.0, -s), "rebote": math.cos(4 * math.pi * p),
            "balanceo": s}[kind]


# Estilos: velocidad (>1 = más lento), reparto del tiempo entre medio ciclo izquierdo y derecho, y giros
# (rol, eje, grados, onda). Valores de partida razonables: el agente puede ajustarlos por escena.
STYLES = {
    "cojera": {"velocidad": 1.35, "reparto_i": 0.62, "hundir_cadera": ("apoyo_d", 0.035), "giros": [
        ("pecho", "adelante", 9, "apoyo_d"),      # el tronco se vuelca sobre la pierna mala para descargarla
        ("cabeza", "adelante", -5, "apoyo_d"),
        ("rodilla_d", "lado", -14, "fijo"),       # rodilla mala rígida: se dobla menos
        ("muslo_d", "lado", -6, "fijo"),
        ("brazo_i", "adelante", 12, "apoyo_d"),   # el brazo bueno se abre para equilibrar
    ]},
    "mayor": {"velocidad": 1.45, "reparto_i": 0.5, "hundir_cadera": ("fijo", 0.02), "giros": [
        ("columna", "lado", 10, "fijo"), ("pecho", "lado", 8, "fijo"),        # encorvado hacia delante
        ("cabeza", "lado", -10, "fijo"),                                        # la mirada compensa
        ("rodilla_i", "lado", -8, "fijo"), ("rodilla_d", "lado", -8, "fijo"),  # rodillas algo dobladas
        ("brazo_i", "adelante", -6, "fijo"), ("brazo_d", "adelante", 6, "fijo"),
    ]},
    "triste": {"velocidad": 1.4, "reparto_i": 0.5, "hundir_cadera": ("fijo", 0.01), "giros": [
        ("pecho", "lado", 8, "fijo"), ("cabeza", "lado", 18, "fijo"),         # cabeza gacha
        ("hombro_i", "adelante", 8, "fijo"), ("hombro_d", "adelante", -8, "fijo"),  # hombros caídos
    ]},
    "cansado": {"velocidad": 1.6, "reparto_i": 0.5, "hundir_cadera": ("rebote", 0.015), "giros": [
        ("pecho", "lado", 12, "fijo"), ("cabeza", "lado", 10, "rebote"),
        ("brazo_i", "adelante", -4, "fijo"), ("brazo_d", "adelante", 4, "fijo"),
    ]},
    "alegre": {"velocidad": 0.85, "reparto_i": 0.5, "hundir_cadera": ("rebote", -0.02), "giros": [
        ("pecho", "lado", -6, "fijo"), ("cabeza", "lado", -8, "fijo"),        # pecho fuera, barbilla arriba
        ("cabeza", "adelante", 5, "balanceo"),
    ]},
    "enfadado": {"velocidad": 0.9, "reparto_i": 0.5, "hundir_cadera": ("rebote", 0.012), "giros": [
        ("pecho", "lado", 10, "fijo"), ("cabeza", "lado", 4, "fijo"),         # embiste hacia delante
        ("hombro_i", "adelante", -6, "fijo"), ("hombro_d", "adelante", 6, "fijo"),
    ]},
    "sigilo": {"velocidad": 1.5, "reparto_i": 0.5, "hundir_cadera": ("fijo", 0.06), "giros": [
        ("pecho", "lado", 14, "fijo"), ("rodilla_i", "lado", -12, "fijo"), ("rodilla_d", "lado", -12, "fijo"),
    ]},
}
WALKS = ("walk", "walking", "run", "running", "jog")


def mesh_bbox():
    dg = bpy.context.evaluated_depsgraph_get()
    pts = [o.evaluated_get(dg).matrix_world @ Vector(c) for o in bpy.context.scene.objects
           if o.type == "MESH" and o.visible_get() for c in o.evaluated_get(dg).bound_box]
    if not pts:
        return Vector((0, 0, 0)), Vector((0, 0, 0))
    return (Vector([min(p[i] for p in pts) for i in range(3)]), Vector([max(p[i] for p in pts) for i in range(3)]))


def find_bone(arm, role: str) -> str | None:
    pattern = re.compile(ROLES[role])
    return next((b.name for b in arm.data.bones if pattern.search(b.name.lower())), None)


def rig_height(arm) -> float:
    zs = [b.head_local.z for b in arm.data.bones] + [b.tail_local.z for b in arm.data.bones]
    return max(zs) - min(zs) if zs else 1.0


def set_action(arm, act) -> None:
    ad = arm.animation_data_create()
    for track in ad.nla_tracks:
        track.mute = True
    ad.action = act
    slots = getattr(act, "slots", None)
    if slots is not None and len(slots) and hasattr(ad, "action_slot"):
        ad.action_slot = slots[0]


def walk_action(arm) -> str | None:
    names = [a.name for a in bpy.data.actions]
    for word in WALKS:
        hit = next((n for n in names if n.lower().startswith(word)), None)
        if hit:
            return hit
    return None


def left_strike_phase(arm, start: float, length: float, samples: int = 24) -> float:
    """Fase en la que el pie izquierdo está más adelantado (talón al suelo)."""
    foot = find_bone(arm, "pie_i") or find_bone(arm, "rodilla_i")
    if not foot:
        return 0.0
    best, best_p = None, 0.0
    for i in range(samples):
        p = i / samples
        bpy.context.scene.frame_set(int(start + p * length), subframe=(start + p * length) % 1)
        y = arm.pose.bones[foot].head.dot(AXES["adelante"])
        if best is None or y > best:
            best, best_p = y, p
    return best_p


def warp(p: float, share_left: float) -> float:
    """Tiempo nuevo → tiempo del ciclo original. share_left = parte del ciclo nuevo en el medio ciclo izquierdo."""
    return 0.5 * p / share_left if p < share_left else 0.5 + 0.5 * (p - share_left) / (1 - share_left)


def offset_rotation(arm, bone_name: str, axis: str, degrees: float) -> Quaternion:
    rest = arm.data.bones[bone_name].matrix_local.to_3x3().inverted()
    return Quaternion((rest @ AXES[axis]).normalized(), math.radians(degrees))


def bake_style(arm, base_name: str, style: str) -> str:
    """Graba «<base>_<estilo>» a partir del ciclo base. Devuelve el nombre de la acción nueva."""
    st, base = STYLES[style], bpy.data.actions[base_name]
    set_action(arm, base)
    start, end = base.frame_range
    length = max(1.0, end - start)
    p0 = left_strike_phase(arm, start, length)
    frames = max(8, round(length * st["velocidad"]))
    poses = []
    for i in range(frames):
        t = (warp(i / frames, st["reparto_i"]) + p0) % 1.0
        f = start + t * length
        bpy.context.scene.frame_set(int(f), subframe=f % 1)
        poses.append({pb.name: (pb.location.copy(), pb.rotation_quaternion.copy(), pb.scale.copy())
                      for pb in arm.pose.bones})
    act = bpy.data.actions.new(f"{base_name}_{style}")
    act.use_fake_user = True
    set_action(arm, act)
    hips, height = find_bone(arm, "cadera"), rig_height(arm)
    turns = [(find_bone(arm, role), axis, deg, kind) for role, axis, deg, kind in st["giros"]]
    for i, pose_i in enumerate(poses + poses[:1]):           # el último = el primero: ciclo sin salto
        p = (i % frames) / frames
        for name, (loc, rot, scale) in pose_i.items():
            pb = arm.pose.bones[name]
            pb.rotation_mode = "QUATERNION"
            pb.location, pb.rotation_quaternion, pb.scale = loc, rot, scale
        for name, axis, deg, kind in turns:
            if name:
                pb = arm.pose.bones[name]
                pb.rotation_quaternion = offset_rotation(arm, name, axis, deg * wave(kind, p)) @ pb.rotation_quaternion
        if hips:
            kind, amount = st["hundir_cadera"]
            rest = arm.data.bones[hips].matrix_local.to_3x3().inverted()
            arm.pose.bones[hips].location -= rest @ AXES["arriba"] * (amount * height * wave(kind, p))
        for pb in arm.pose.bones:
            for path in ("location", "rotation_quaternion", "scale"):
                pb.keyframe_insert(path, frame=1 + i, group=pb.name)
    return act.name


def fall_angle(phase: float) -> float:
    """Ángulo de caída (grados) en la fase 0-1: cae acelerando (gravedad), golpe, pequeño rebote y reposo."""
    impact = 0.7
    if phase <= impact:
        return 88.0 * (phase / impact) ** 2        # como un péndulo invertido: lento al principio, rápido al final
    if phase <= 0.82:
        return 88.0 - 8.0 * math.sin(math.pi * (phase - impact) / 0.12)   # rebote del cuerpo al chocar
    return 88.0


def fall(arm, roots, phase: float, direction: str = "adelante") -> None:
    """Caída procedural para un fotograma fijo: el cuerpo pivota sobre los pies, con reflejos de protección."""
    angle = fall_angle(max(0.0, min(1.0, phase)))
    lo, hi = mesh_bbox()
    forward, side = AXES["adelante"], AXES["lado"]
    if max(hi.x - lo.x, hi.y - lo.y) > hi.z - lo.z:      # más largo que alto: cuadrúpedo, el lomo marca "adelante"
        forward, side = (Vector((1, 0, 0)), Vector((0, 1, 0))) if hi.x - lo.x > hi.y - lo.y else (forward, side)
    axis = side if direction in ("adelante", "atras") else forward
    sign = 1.0 if direction in ("adelante", "derecha") else -1.0
    tilt = Quaternion(axis, math.radians(angle * sign))
    pivot = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))     # gira sobre los pies, no sobre el ombligo
    turn = Matrix.Translation(pivot) @ tilt.to_matrix().to_4x4() @ Matrix.Translation(-pivot)
    for o in roots:
        o.matrix_world = turn @ o.matrix_world
    bpy.context.view_layer.update()
    k = angle / 88.0
    arms = k if phase < 0.7 else 0.2      # los brazos frenan la caída; tras el golpe se relajan y el cuerpo se apoya
    reflexes = [("brazo_i", "lado", -70 * arms), ("brazo_d", "lado", -70 * arms),   # brazos adelante para frenar
                ("cabeza", "lado", -20 * k),                                  # cabeza atrás, protege la cara
                ("rodilla_i", "lado", -15 * k), ("rodilla_d", "lado", -25 * k)]   # una pierna cede antes
    for role, ax, deg in (reflexes if arm else []):
        name = find_bone(arm, role)
        if name:
            pb = arm.pose.bones[name]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = offset_rotation(arm, name, ax, deg) @ pb.rotation_quaternion
    bpy.context.view_layer.update()
    lo, _ = mesh_bbox()
    if lo.z < 0 or phase >= 0.7:       # tras el impacto el cuerpo queda apoyado en el suelo, nunca atravesándolo
        for o in roots:
            o.matrix_world = Matrix.Translation((0, 0, -lo.z)) @ o.matrix_world
