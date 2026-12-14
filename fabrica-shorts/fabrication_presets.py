"""Recursos del taller 3D para la FlashForge Adventurer 5M (un color, 220x220x220 mm, boquilla 0,4 mm).

Preajustes de laminado (material x calidad) y biblioteca de modelos base paramétricos (OpenSCAD).
Los valores son ajustes estándar seguros para esta clase de impresora, no datos oficiales del fabricante:
son una base que hay que afinar tras la primera impresión real de cada material.
"""
from __future__ import annotations

# Ajustes por material: temperaturas (°C), ventilador (%), velocidades (mm/s), retracción (mm).
MATERIALS = {
    "PLA": {"label": "PLA", "filament_type": "PLA", "filament_density": "1.24",
            "temperature": "210", "first_layer_temperature": "215",
            "bed_temperature": "60", "first_layer_bed_temperature": "60",
            "min_fan_speed": "100", "max_fan_speed": "100", "disable_fan_first_layers": "1"},
    "PETG": {"label": "PETG", "filament_type": "PETG", "filament_density": "1.27",
             "temperature": "240", "first_layer_temperature": "240",
             "bed_temperature": "70", "first_layer_bed_temperature": "70",
             "min_fan_speed": "30", "max_fan_speed": "50", "disable_fan_first_layers": "3",
             "perimeter_speed": "90", "external_perimeter_speed": "60", "infill_speed": "120",
             "retract_length": "1", "retract_speed": "30"},
    "TPU": {"label": "TPU (flexible, 95A o más duro)", "filament_type": "FLEX", "filament_density": "1.21",
            "temperature": "225", "first_layer_temperature": "225",
            "bed_temperature": "45", "first_layer_bed_temperature": "45",
            "min_fan_speed": "60", "max_fan_speed": "100", "disable_fan_first_layers": "1",
            "perimeter_speed": "30", "external_perimeter_speed": "25", "infill_speed": "35",
            "first_layer_speed": "15", "travel_speed": "150", "retract_length": "0.4", "retract_speed": "20",
            "default_acceleration": "2000"},
}

# Calidad: altura de capa y capas macizas arriba/abajo.
QUALITIES = {
    "borrador": {"label": "Borrador · 0,28 mm (rápido)", "layer_height": "0.28", "first_layer_height": "0.3",
                 "top_solid_layers": "3", "bottom_solid_layers": "3"},
    "estandar": {"label": "Estándar · 0,20 mm", "layer_height": "0.2", "first_layer_height": "0.25",
                 "top_solid_layers": "4", "bottom_solid_layers": "3"},
    "fino": {"label": "Fino · 0,12 mm (lento, más detalle)", "layer_height": "0.12", "first_layer_height": "0.2",
             "top_solid_layers": "7", "bottom_solid_layers": "5"},
}


def slice_overrides(material: str = "PLA", quality: str = "estandar", infill: int = 0,
                    supports: bool = False, brim_mm: float = 0) -> tuple[dict, str]:
    """Ajustes que se aplican sobre el perfil base y su descripción legible."""
    mat = MATERIALS.get(material.upper() if material else "PLA") or MATERIALS["PLA"]
    qual = QUALITIES.get(quality or "estandar") or QUALITIES["estandar"]
    values = {k: v for k, v in {**mat, **qual}.items() if k != "label"}
    if infill:
        values["fill_density"] = f"{max(0, min(100, int(infill)))}%"
    if supports:
        values.update(support_material="1", support_material_auto="1", support_material_threshold="50",
                      support_material_contact_distance="0.2")
    if brim_mm:
        values["brim_width"] = str(max(0.0, min(20.0, float(brim_mm))))
    elif mat["filament_type"] == "FLEX":
        values["brim_width"] = "0"
    label = f"{mat['label']} · {qual['label'].split(' (')[0]}" + (f" · relleno {values['fill_density']}" if infill else "") \
        + (" · con soportes" if supports else "") + (f" · borde {values['brim_width']} mm" if brim_mm else "")
    return values, label


def apply_overrides(ini: str, values: dict) -> str:
    """Sustituye o añade claves «clave = valor» en un perfil de PrusaSlicer."""
    lines, seen = [], set()
    for line in ini.splitlines():
        key = line.split("=", 1)[0].strip()
        if "=" in line and key in values:
            lines.append(f"{key} = {values[key]}")
            seen.add(key)
        else:
            lines.append(line)
    lines += [f"{k} = {v}" for k, v in values.items() if k not in seen]
    return "\n".join(lines) + "\n"


# Biblioteca de modelos base. Cada parámetro: (valor por defecto, mínimo, máximo, descripción).
LIBRARY = {
    "cubo_calibracion": {
        "title": "Cubo de calibración 20 mm", "use": "Comprobar medidas X/Y/Z y la primera capa.",
        "params": {"lado": (20, 10, 50, "lado en mm")},
        "scad": """
lado = 20;
difference() {
  cube([lado, lado, lado]);
  // marcas para orientar: X en la cara frontal, Y en la lateral, Z arriba
  translate([lado/2 - 1.5, -0.01, lado/2 - 4]) cube([3, 0.6, 8]);
  translate([-0.01, lado/2 - 4, lado/2 - 1.5]) cube([0.6, 8, 3]);
  translate([lado/2 - 1.5, lado/2 - 1.5, lado - 0.6]) cube([3, 3, 0.61]);
}""",
    },
    "prueba_tolerancias": {
        "title": "Prueba de tolerancias (agujeros y pivotes)", "use": "Saber qué holgura necesitan tus encajes.",
        "params": {"holgura_max": (0.5, 0.2, 1.0, "holgura mayor en mm")},
        "scad": """
holgura_max = 0.5;
$fn = 64;
pasos = [0.1, 0.2, 0.3, 0.4, holgura_max];
difference() {
  cube([86, 22, 4]);
  for (i = [0:4]) translate([9 + i * 17, 11, -1]) cylinder(d = 8 + pasos[i] * 2, h = 6);
}
for (i = [0:4]) translate([9 + i * 17, 34, 0]) union() { cylinder(d = 12, h = 2); cylinder(d = 8, h = 8); }""",
    },
    "prueba_puentes": {
        "title": "Prueba de puentes y voladizos", "use": "Ver cómo imprime tramos al aire (ventilador y velocidad).",
        "params": {"luz_max": (50, 20, 80, "puente más largo en mm")},
        "scad": """
luz_max = 50;
luces = [10, 20, 30, luz_max];
for (i = [0:3]) translate([0, i * 14, 0]) union() {
  cube([5, 10, 10]);
  translate([5 + luces[i], 0, 0]) cube([5, 10, 10]);
  translate([0, 0, 10]) cube([10 + luces[i], 10, 1.6]);
}""",
    },
    "caja": {
        "title": "Caja con reborde para tapa", "use": "Caja paramétrica; imprime aparte «Tapa de caja» con las mismas medidas.",
        "params": {"ancho": (80, 20, 210, "mm"), "fondo": (60, 20, 210, "mm"), "alto": (40, 10, 200, "mm"),
                   "pared": (2, 1.2, 5, "grosor de pared mm")},
        "scad": """
ancho = 80; fondo = 60; alto = 40; pared = 2;
difference() {
  cube([ancho, fondo, alto]);
  translate([pared, pared, pared]) cube([ancho - 2*pared, fondo - 2*pared, alto]);
  translate([pared/2, pared/2, alto - 3]) cube([ancho - pared, fondo - pared, 4]);
}""",
    },
    "tapa_caja": {
        "title": "Tapa de caja", "use": "Encaja en «Caja» con las mismas medidas (holgura 0,3 mm).",
        "params": {"ancho": (80, 20, 210, "mm"), "fondo": (60, 20, 210, "mm"), "pared": (2, 1.2, 5, "mm"),
                   "holgura": (0.3, 0.1, 0.8, "mm")},
        "scad": """
ancho = 80; fondo = 60; pared = 2; holgura = 0.3;
cube([ancho, fondo, 1.6]);
translate([pared/2 + holgura, pared/2 + holgura, 1.6])
  difference() {
    cube([ancho - pared - 2*holgura, fondo - pared - 2*holgura, 2.6]);
    translate([pared, pared, -1]) cube([ancho - 3*pared - 2*holgura, fondo - 3*pared - 2*holgura, 5]);
  }""",
    },
    "gancho_pared": {
        "title": "Gancho de pared", "use": "Gancho para atornillar (2 agujeros de 4 mm avellanados).",
        "params": {"ancho": (20, 10, 40, "mm"), "salida": (35, 15, 80, "cuánto sobresale mm")},
        "scad": """
ancho = 20; salida = 35;
$fn = 48;
difference() {
  cube([ancho, 4, 70]);
  for (z = [15, 55]) translate([ancho/2, -1, z]) rotate([-90, 0, 0]) union() {
    cylinder(d = 4.2, h = 7); translate([0, 0, 2.5]) cylinder(d1 = 4.2, d2 = 8.5, h = 2.6); }
}
translate([0, 0, 0]) cube([ancho, salida, 5]);
translate([0, salida - 5, 0]) cube([ancho, 5, 14]);""",
    },
    "bandeja_organizadora": {
        "title": "Bandeja organizadora con divisiones", "use": "Cajón o escritorio; elige filas y columnas.",
        "params": {"ancho": (120, 40, 210, "mm"), "fondo": (80, 30, 210, "mm"), "alto": (25, 10, 100, "mm"),
                   "columnas": (3, 1, 8, "divisiones"), "filas": (2, 1, 8, "divisiones")},
        "scad": """
ancho = 120; fondo = 80; alto = 25; columnas = 3; filas = 2;
pared = 1.6;
difference() {
  cube([ancho, fondo, alto]);
  for (c = [0:columnas-1], f = [0:filas-1])
    translate([pared + c * (ancho - pared) / columnas, pared + f * (fondo - pared) / filas, 1.2])
      cube([(ancho - pared) / columnas - pared, (fondo - pared) / filas - pared, alto]);
}""",
    },
    "soporte_movil": {
        "title": "Soporte de móvil de escritorio", "use": "Inclinación ajustable; cabe un móvil con funda.",
        "params": {"ancho": (80, 50, 160, "mm"), "angulo": (65, 50, 80, "inclinación grados"),
                   "grosor_movil": (12, 6, 20, "hueco para el móvil mm")},
        "scad": """
ancho = 80; angulo = 65; grosor_movil = 12;
respaldo = 85; base = 75;
intersection() {
  union() {
    cube([ancho, base, 4]);
    // respaldo inclinado hacia atrás
    translate([0, base - 30, 0]) rotate([-(90 - angulo), 0, 0]) cube([ancho, 5, respaldo]);
    // tope delantero donde apoya el móvil
    translate([0, base - 30 - grosor_movil - 5, 0]) cube([ancho, 5, 14]);
    // refuerzo trasero bajo el respaldo
    translate([ancho/2 - 3, base - 30, 0]) cube([6, 30, 40]);
  }
  translate([-1, -1, 0]) cube([ancho + 2, 220, 220]);   // nada por debajo de la cama
}
""",
    },
}


def catalog() -> dict:
    """Lo que el panel muestra para elegir: materiales, calidades y modelos base con sus parámetros."""
    return {"materials": {k: v["label"] for k, v in MATERIALS.items()},
            "qualities": {k: v["label"] for k, v in QUALITIES.items()},
            "library": {k: {"title": v["title"], "use": v["use"],
                            "params": {p: {"default": d, "min": lo, "max": hi, "label": t}
                                       for p, (d, lo, hi, t) in v["params"].items()}}
                        for k, v in LIBRARY.items()},
            "note": "Ajustes estándar seguros para la Adventurer 5M; afínalos tras la primera impresión de cada material."}


def library_args(name: str, params: dict | None) -> tuple[str, list[str]]:
    """Código SCAD del modelo y los -D de OpenSCAD con los parámetros dentro de sus límites."""
    item = LIBRARY.get(name)
    if not item:
        raise ValueError("Ese modelo no está en la biblioteca.")
    args = []
    for key, (default, lo, hi, _) in item["params"].items():
        try:
            value = float((params or {}).get(key, default))
        except (TypeError, ValueError):
            value = float(default)
        args += ["-D", f"{key}={max(lo, min(hi, value))}"]
    return item["scad"], args
