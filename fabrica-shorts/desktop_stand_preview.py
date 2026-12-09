"""Render a bounded CPU preview of the GÉNESIS stand in Blender."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

output = Path(sys.argv[sys.argv.index("--") + 1])
scene = bpy.context.scene
center = Vector((40, 27.5, 10))
camera = bpy.data.objects.new("Cámara de revisión", bpy.data.cameras.new("Cámara de revisión"))
scene.collection.objects.link(camera)
camera.location = (125, -95, 98)
camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
camera.data.type = "ORTHO"
camera.data.ortho_scale = 121
scene.camera = camera

light = bpy.data.objects.new("Luz de revisión", bpy.data.lights.new("Luz de revisión", type="SUN"))
scene.collection.objects.link(light)
light.rotation_euler = (-.5, -.6, -.2)
light.data.energy = 2
scene.world = bpy.data.worlds.new("Fondo neutro")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.26, .30, .35, 1)
scene.world.node_tree.nodes["Background"].inputs[1].default_value = .6
for obj in scene.objects:
    if obj.type == "MESH":
        plastic = bpy.data.materials.new("Material de revisión")
        plastic.diffuse_color = (.05, .32, .62, 1)
        obj.data.materials.append(plastic)

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.use_denoising = False
scene.render.threads_mode = "FIXED"
scene.render.threads = 2
scene.render.resolution_x = 640
scene.render.resolution_y = 480
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = str(output)
bpy.ops.render.render(write_still=True)
