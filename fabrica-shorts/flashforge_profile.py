"""Adventurer 5M capabilities and checks for Blender's binary STL exports."""
import math
import struct

PROFILE = {
    "model": "Flashforge Adventurer 5M",
    "build_volume_mm": (220, 220, 220),
    "kinematics": "CoreXY",
    "frame": "Metálico",
    "max_speed_mm_s": 600,
    "max_acceleration_mm_s2": 20000,
    "nozzle_system": "Quick Swap",
    "nozzles_mm": ("0.25", "0.4", "0.6", "0.8"),
    "max_hotend_c": 280,
    "max_bed_c": 110,
    "materials": ("PLA", "PETG", "TPU", "PLA-CF", "PETG-CF"),
    "connectivity": ("Wi-Fi", "Ethernet", "USB"),
    "touchscreen_inches": 4.3,
    "features": ("Nivelación automática", "Placa PEI magnética", "Extrusor directo"),
    "slicers": ("FlashPrint 5", "PrusaSlicer", "Orca Slicer", "Orca-Flashforge"),
}


def check_selection(nozzle, material):
    if nozzle not in PROFILE["nozzles_mm"] or material not in PROFILE["materials"]:
        raise ValueError("Selecciona una boquilla y un material del perfil Adventurer 5M.")


def stl_dimensions(path):
    with path.open("rb") as source:
        header = source.read(84)
        if len(header) != 84:
            raise ValueError("El STL binario está incompleto.")
        count = struct.unpack_from("<I", header, 80)[0]
        if not count or path.stat().st_size != 84 + 50 * count:
            raise ValueError("El STL binario tiene un tamaño incorrecto.")
        lower = [math.inf] * 3
        upper = [-math.inf] * 3
        for _ in range(count):
            triangle = source.read(50)
            if len(triangle) != 50:
                raise ValueError("El STL binario está incompleto.")
            for vertex in (12, 24, 36):
                for axis, value in enumerate(struct.unpack_from("<3f", triangle, vertex)):
                    if not math.isfinite(value):
                        raise ValueError("El STL contiene coordenadas no válidas.")
                    lower[axis] = min(lower[axis], value)
                    upper[axis] = max(upper[axis], value)
    return tuple(high - low for low, high in zip(lower, upper))


def prepare_profile(stl, nozzle, material):
    check_selection(nozzle, material)
    dimensions = stl_dimensions(stl)
    if any(size <= 0 or size > limit for size, limit in zip(dimensions, PROFILE["build_volume_mm"])):
        raise ValueError("La pieza debe tener volumen y caber en 220 × 220 × 220 mm en esta orientación.")
    return {
        "printer": PROFILE,
        "part_dimensions_mm": dimensions,
        "selected_nozzle_mm": float(nozzle),
        "selected_material": material,
        "slicer_required": True,
    }
