"""Escena de ejemplo de la guía BLENDER_AGENTES.md (Blender 5.2, Cycles en CPU): modelado, materiales,
3 luces, cámara con desenfoque, animación y efectos. Uso: blender -b --factory-startup -P blender_demo.py -- salida.png [fotograma]"""
import bpy, bmesh, math, sys
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = args[0] if args else "/tmp/demo.png"
FRAME = int(args[1]) if len(args) > 1 else 1

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------- 1. Modelado: malla por código + modificadores no destructivos ----------
def esfera_rocosa(nombre, radio=1.0):
    mesh = bpy.data.meshes.new(nombre)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=radio)
    bm.to_mesh(mesh); bm.free()
    obj = bpy.data.objects.new(nombre, mesh)
    scene.collection.objects.link(obj)
    tex = bpy.data.textures.new(nombre + "_ruido", type="CLOUDS"); tex.noise_scale = 0.6
    obj.modifiers.new("Subdividir", "SUBSURF").levels = 2
    d = obj.modifiers.new("Esculpir", "DISPLACE"); d.texture = tex; d.strength = 0.25
    for p in mesh.polygons: p.use_smooth = True
    return obj

def caja_biselada(nombre, tam, pos):
    bpy.ops.mesh.primitive_cube_add(size=1, location=pos)
    obj = bpy.context.object; obj.name = nombre; obj.scale = tam
    bpy.ops.object.transform_apply(scale=True)
    b = obj.modifiers.new("Bisel", "BEVEL"); b.width = 0.05; b.segments = 3
    return obj

roca = esfera_rocosa("Roca", 0.8); roca.location = (0, 0, 0.8)
pedestal = caja_biselada("Pedestal", (1.6, 1.6, 0.3), (0, 0, -0.15))
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -0.3)); suelo = bpy.context.object

# ---------- 2. Materiales (Principled BSDF y nodos) ----------
def material(nombre, color, rugosidad=0.5, metal=0.0, emision=None, transmision=0.0):
    m = bpy.data.materials.new(nombre)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rugosidad
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = transmision
    if emision:
        b.inputs["Emission Color"].default_value = (*emision[0], 1)
        b.inputs["Emission Strength"].default_value = emision[1]
    return m

def material_procedural(nombre, a, b_col):
    """Ruido -> rampa de color -> Base Color, y el mismo ruido como relieve (bump)."""
    m = material(nombre, a, 0.7)
    nt = m.node_tree; bsdf = nt.nodes["Principled BSDF"]
    ruido = nt.nodes.new("ShaderNodeTexNoise"); ruido.inputs["Scale"].default_value = 6
    rampa = nt.nodes.new("ShaderNodeValToRGB")
    e0, e1 = rampa.color_ramp.elements
    e0.position, e1.position = 0.4, 0.65          # acercar las marcas = más contraste
    e0.color, e1.color = (*a, 1), (*b_col, 1)
    relieve = nt.nodes.new("ShaderNodeBump"); relieve.inputs["Strength"].default_value = 0.4
    nt.links.new(ruido.outputs["Fac"], rampa.inputs["Fac"])
    nt.links.new(rampa.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(ruido.outputs["Fac"], relieve.inputs["Height"])
    nt.links.new(relieve.outputs["Normal"], bsdf.inputs["Normal"])
    return m

roca.data.materials.append(material_procedural("Piedra", (0.08, 0.07, 0.06), (0.35, 0.3, 0.26)))
pedestal.data.materials.append(material("Metal", (0.8, 0.6, 0.3), 0.25, 1.0))
suelo.data.materials.append(material("Suelo", (0.08, 0.09, 0.12), 0.8))

bpy.ops.mesh.primitive_uv_sphere_add(radius=0.12, location=(0.9, -0.6, 0.15)); gema = bpy.context.object
gema.data.materials.append(material("Gema", (0.2, 0.6, 1.0), 0.05, emision=((0.2, 0.6, 1.0), 8)))

# ---------- 3. Luces: esquema de 3 puntos + mundo ----------
def luz(nombre, tipo, energia, pos, color=(1, 1, 1), tam=1.0):
    d = bpy.data.lights.new(nombre, tipo); d.energy = energia; d.color = color
    if tipo == "AREA": d.size = tam          # más grande = sombra más suave
    if tipo in ("POINT", "SPOT"): d.shadow_soft_size = tam
    o = bpy.data.objects.new(nombre, d); scene.collection.objects.link(o); o.location = pos
    o.rotation_euler = (Vector((0, 0, 0.8)) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    return o

luz("Principal", "AREA", 220, (3, -3, 4), (1.0, 0.95, 0.88), 1.5)   # clave: cálida, 45°
luz("Relleno", "AREA", 50, (-4, -2, 2), (0.8, 0.88, 1.0), 4.0)     # relleno: fría, suave, 1/3
luz("Contra", "SPOT", 600, (0, 4, 3.5), (0.7, 0.8, 1.0), 0.2)       # contraluz: perfila la silueta

world = bpy.data.worlds.new("Mundo"); scene.world = world
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.02, 0.025, 0.05, 1); bg.inputs["Strength"].default_value = 1.0
# Con un HDRI: nt.nodes.new("ShaderNodeTexEnvironment").image = bpy.data.images.load(ruta) -> Background.Color

# ---------- 4. Cámara con profundidad de campo ----------
cam_d = bpy.data.cameras.new("Camara"); cam_d.lens = 50
cam_d.dof.use_dof = True; cam_d.dof.focus_object = roca; cam_d.dof.aperture_fstop = 2.8
cam = bpy.data.objects.new("Camara", cam_d); scene.collection.objects.link(cam); scene.camera = cam
cam.location = (5.2, -5.6, 2.8)
cam.rotation_euler = (roca.location - cam.location).to_track_quat("-Z", "Y").to_euler()

# ---------- 5. Animación: fotogramas clave + interpolación ----------
scene.frame_start, scene.frame_end, scene.render.fps = 1, 48, 24
roca.rotation_euler = (0, 0, 0); roca.keyframe_insert("rotation_euler", frame=1)
roca.rotation_euler = (0, 0, math.radians(180)); roca.keyframe_insert("rotation_euler", frame=48)
gema.location.z = 0.15; gema.keyframe_insert("location", frame=1)
gema.location.z = 0.6; gema.keyframe_insert("location", frame=24)
gema.location.z = 0.15; gema.keyframe_insert("location", frame=48)
scene.frame_set(FRAME)

# ---------- 6. Efectos: compositor (brillo/glare + viñeta) ----------
comp = bpy.data.node_groups.new("Efectos", "CompositorNodeTree")
comp.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
n = comp.nodes
capa = n.new("CompositorNodeRLayers")
glare = n.new("CompositorNodeGlare")
glare.inputs["Type"].default_value = "Bloom"; glare.inputs["Threshold"].default_value = 1.0
glare.inputs["Strength"].default_value = 0.6
lente = n.new("CompositorNodeLensdist"); lente.inputs["Dispersion"].default_value = 0.01
salida = n.new("NodeGroupOutput")
comp.links.new(capa.outputs["Image"], glare.inputs["Image"])
comp.links.new(glare.outputs["Image"], lente.inputs["Image"])
comp.links.new(lente.outputs["Image"], salida.inputs["Image"])
scene.compositing_node_group = comp
# OBLIGATORIO en nuestros equipos: el compositor viene en GPU por defecto y sin GPU Blender se cae.
scene.render.compositor_device = "CPU"

# ---------- 7. Render: Cycles en CPU, ajustes para equipos modestos ----------
r = scene.render
r.engine = "CYCLES"; scene.cycles.device = "CPU"
scene.cycles.samples = 24; scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4                      # menos rebotes = más rápido
r.resolution_x, r.resolution_y, r.resolution_percentage = 640, 360, 100
scene.view_settings.view_transform = "AgX"; scene.view_settings.look = "AgX - Medium High Contrast"
r.filepath = OUT
bpy.ops.render.render(write_still=True)
print("RENDER_OK", OUT)
