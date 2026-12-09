"""Generate an editable desk card stand and a millimetre STL using Blender."""
from pathlib import Path
import sys

import bpy

output = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
# Side profile in millimetres. Extrude it across the full width.
profile = [(0, 0), (55, 0), (55, 6), (33, 6), (43, 26), (36, 26),
           (25, 6), (18, 6), (18, 12), (12, 12), (12, 6), (0, 6)]
n = len(profile)
vertices = [(x, y, z) for x in (0, 80) for y, z in profile]
faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
faces.extend((i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n))
mesh = bpy.data.meshes.new("Perfil de soporte")
mesh.from_pydata(vertices, [], faces)
mesh.update()
obj = bpy.data.objects.new("Soporte de sobremesa · 80 × 55 × 26 mm", mesh)
bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
bpy.context.scene.unit_settings.system = "METRIC"
bpy.context.scene.unit_settings.scale_length = .001
bpy.ops.wm.save_as_mainfile(filepath=str(output / "soporte.blend"))
if hasattr(bpy.ops.wm, "stl_export"):
    bpy.ops.wm.stl_export(filepath=str(output / "soporte.stl"), use_scene_unit=False)
else:
    bpy.ops.export_mesh.stl(filepath=str(output / "soporte.stl"), use_scene_unit=False)
