#!/usr/bin/env bash
# GÉNESIS · Prueba de animación 3D en la PS4 (solo medición, no sube nada).
# 48 fotogramas (2 s a 24 fps), 640x360, Cycles por CPU, 32 muestras. Escena: mono girando sobre un suelo.
set -euo pipefail
OUT="$HOME/genesis-bench"; mkdir -p "$OUT/frames"; cd "$OUT"
command -v blender >/dev/null || { echo "Falta Blender. Instálalo con: sudo pacman -S --needed blender"; exit 1; }
cat > scene.py <<'PY'
import bpy, math, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = "CYCLES"; s.cycles.device = "CPU"; s.cycles.samples = 32; s.cycles.use_denoising = False
s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 640, 360, 100
s.frame_start, s.frame_end, s.render.fps = 1, 48, 24
bpy.ops.mesh.primitive_plane_add(size=20)
bpy.ops.mesh.primitive_monkey_add(location=(0, 0, 1)); m = bpy.context.object
bpy.ops.object.shade_smooth(); m.modifiers.new("s", "SUBSURF").levels = 2
mat = bpy.data.materials.new("m"); mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.2, 0.4, 1, 1); m.data.materials.append(mat)
m.rotation_euler = (0, 0, 0); m.keyframe_insert("rotation_euler", frame=1)
m.rotation_euler = (0, 0, math.pi * 2); m.keyframe_insert("rotation_euler", frame=48)
bpy.ops.object.light_add(type="SUN", location=(4, -4, 8)); bpy.context.object.data.energy = 4
bpy.ops.object.camera_add(location=(0, -6, 2.5), rotation=(math.radians(75), 0, 0)); s.camera = bpy.context.object
w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.07, 0.15, 1)
s.render.filepath = sys.argv[-1]
PY
temp() { cat /sys/class/hwmon/hwmon*/temp*_input /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1 | awk '{printf "%.0f", $1/1000}'; }
( while sleep 5; do echo "$(date +%s) $(temp)" >> temps.log; done ) & TP=$!
: > temps.log; echo "Empieza: $(date +%T) · temperatura $(temp) °C · núcleos $(nproc)"
T0=$(date +%s.%N)
blender -b -P scene.py -a -- "$OUT/frames/f_####" 2>&1 | tee render.log | grep --line-buffered -E "^Fra:[0-9]+ .*Time:|Saved:" | grep --line-buffered Saved || true
T1=$(date +%s.%N); kill $TP 2>/dev/null || true
N=$(ls frames/f_*.png 2>/dev/null | wc -l)
python3 - "$T0" "$T1" "$N" <<'PY'
import sys, pathlib
t0, t1, n = float(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
tot = t1 - t0
temps = [int(l.split()[1]) for l in pathlib.Path("temps.log").read_text().split("\n") if len(l.split()) == 2 and l.split()[1].isdigit()]
spf = tot / n if n else float("nan")
r = [f"Fotogramas: {n}/48", f"Total: {tot:.0f} s", f"Por fotograma: {spf:.1f} s",
     f"Temperatura máx: {max(temps) if temps else '—'} °C",
     f"1 s de animación (24 fps) a 640x360: {spf*24/60:.1f} min",
     f"10 s a 640x360: {spf*240/60:.0f} min",
     f"10 s a 1080x1920 (~9 veces más píxeles): {spf*240*9/3600:.1f} h (aprox.)"]
print("\n".join(["== RESULTADO PRUEBA PS4 =="] + r))
pathlib.Path("resultado.txt").write_text("\n".join(r) + "\n")
PY
echo "Guardado en $OUT/resultado.txt"
