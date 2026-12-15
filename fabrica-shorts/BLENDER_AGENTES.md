# Blender para los agentes de GÉNESIS

Esta guía es para los agentes que trabajan con Blender: el taller de personajes 3D y los nodos con `blender` en sus herramientas. Explica cómo manejarlo de verdad: modelar, poner materiales, iluminar, controlar las sombras, encuadrar, añadir efectos y animar. Todo está pensado para nuestros equipos.

Todo el código se ha probado en **Blender 5.2 LTS** en el Kali (i5 M 430, sin AVX y sin GPU útil). El ejemplo completo y ejecutable está en [`blender_demo.py`](./blender_demo.py):

```bash
blender -b --factory-startup -P blender_demo.py -- /tmp/prueba.png 12   # fotograma 12
```

Para los personajes del kit, ver [PERSONAJES_3D.md](./PERSONAJES_3D.md). Esta guía amplía la parte de escena, luz y efectos.

---

## 0. Reglas de la casa (antes de tocar nada)

| Regla | Por qué |
|---|---|
| **Cycles en CPU**: `scene.cycles.device = "CPU"`. Nada de EEVEE. | EEVEE necesita GPU con OpenGL moderno. Nuestros nodos no la tienen. |
| **Compositor en CPU**: `scene.render.compositor_device = "CPU"`. | En Blender 5 el compositor viene en GPU por defecto y **Blender se cae (crash)** sin GPU. Comprobado. |
| **Imagen fija por defecto.** Solo se anima si lo piden. | Un fotograma de 640×360 con 24 muestras tarda unos **24 s** en el Kali. 2 s de vídeo (48 fotogramas) son ~20 min. |
| **Siempre en segundo plano**: `blender -b --factory-startup -P script.py -- args`. | No hay pantalla en los nodos. `--factory-startup` evita sorpresas de configuraciones guardadas. |
| **Rutas absolutas** en `render.filepath`. | Con rutas relativas Blender escribe en sitios inesperados. |
| **Respeta el guardián térmico** del nodo (PS4: 75 °C). | Un render largo calienta mucho. Si salta, se espera; no se fuerza. |
| **Solo material CC0 o hecho aquí.** | Licencias limpias para publicar. |

Presupuesto orientativo en el Kali (Cycles CPU, con denoise):

| Uso | Resolución | Muestras | Tiempo por fotograma |
|---|---|---|---|
| Vista previa | 360×640 | 8-16 | 8-17 s |
| Imagen final de short | 1080×1920 | 32-64 | 2-6 min |
| Escena con efectos (demo) | 640×360 | 24 | ~24 s |

---

## 1. Modelado

### 1.1 Primitivas y modificadores (no destructivo)
Lo más seguro es partir de primitivas y dar forma con **modificadores**. Se pueden ajustar sin estropear la malla.

```python
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
obj = bpy.context.object
obj.scale = (1.6, 1.6, 0.3); bpy.ops.object.transform_apply(scale=True)  # aplicar escala ANTES del bisel
b = obj.modifiers.new("Bisel", "BEVEL"); b.width = 0.05; b.segments = 3   # bordes redondeados que captan luz
obj.modifiers.new("Suave", "SUBSURF").levels = 2                          # superficie orgánica
```

| Modificador | Para qué |
|---|---|
| `BEVEL` | Bordes que brillan: hace que todo parezca "real" y no de plástico. |
| `SUBSURF` | Suaviza (personajes, rocas, objetos orgánicos). |
| `MIRROR` | Modelas media figura y la otra mitad sale sola. |
| `SOLIDIFY` | Da grosor a planos (ropa, hojas, paredes). |
| `ARRAY` | Repeticiones (escaleras, vallas, columnas). |
| `DISPLACE` + textura | "Esculpido" por código: rocas, terreno, piel con relieve. |
| `DECIMATE` | Bajar polígonos si el render va lento. |

### 1.2 Malla desde cero con `bmesh`
```python
mesh = bpy.data.meshes.new("Roca"); bm = bmesh.new()
bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.8)
bm.to_mesh(mesh); bm.free()
obj = bpy.data.objects.new("Roca", mesh); scene.collection.objects.link(obj)
tex = bpy.data.textures.new("Ruido", type="CLOUDS"); tex.noise_scale = 0.6
d = obj.modifiers.new("Esculpir", "DISPLACE"); d.texture = tex; d.strength = 0.25
for p in mesh.polygons: p.use_smooth = True   # sombreado suave
```

### 1.3 Esculpido, retopología y rig
Los pinceles, el remallado (Voxel/Quadriflow), la retopología con Shrinkwrap, el horneado de normales y el rig con Rigify están en [PERSONAJES_3D.md §3](./PERSONAJES_3D.md). Resumen:

**forma → retopología → materiales con nombre → rig → pose → cámara y luz.**

---

## 2. Materiales (shaders)

Todo pasa por el **Principled BSDF**. Los nombres de entrada de Blender 5 son estos:

| Entrada | Qué hace | Valores típicos |
|---|---|---|
| `Base Color` | Color. | — |
| `Roughness` | 0 = espejo, 1 = mate. | Plástico 0.4 · tela 0.8 · metal pulido 0.2 |
| `Metallic` | 0 o 1, casi nunca intermedio. | Metal 1.0 |
| `Transmission Weight` | Cristal, agua (más lento de renderizar). | 1.0 + Roughness 0.05 |
| `Emission Color` / `Emission Strength` | Brilla por sí mismo (neones, pantallas, magia). | Fuerza 5-20 |
| `Normal` | Relieve sin geometría (nodo `Bump`). | — |

```python
def material(nombre, color, rugosidad=0.5, metal=0.0):
    m = bpy.data.materials.new(nombre)              # en Blender 5 ya trae nodos
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rugosidad
    b.inputs["Metallic"].default_value = metal
    return m
obj.data.materials.append(material("Metal", (0.8, 0.6, 0.3), 0.25, 1.0))
```

**Material procedural** (piedra, óxido, piel con manchas, sin imágenes): Ruido → Rampa de color → Base Color, y el mismo ruido → Bump → Normal. El código está en `material_procedural()` de `blender_demo.py`. Si las marcas de la rampa están más juntas (0.4 y 0.65), el contraste es mayor.

Consejos:
- Nada es negro puro ni blanco puro: usa de 0.02 a 0.9.
- Pon nombre a los materiales (Skin, Hair, Clothes, Metal) para poder recolorearlos por partes.
- El cristal y el volumen (humo, niebla) multiplican el tiempo de render. Úsalos solo si aportan.

---

## 3. Iluminación

### 3.1 Esquema de 3 puntos (el que se usa por defecto)
| Luz | Dónde | Fuerza | Color | Función |
|---|---|---|---|---|
| **Principal** (clave) | 45° al lado y arriba de la cámara | 100 % | Cálida (1, 0.95, 0.88) | Da forma y la sombra principal. |
| **Relleno** | Lado contrario, más baja | ~25-35 % | Fría (0.8, 0.88, 1) | Aclara las sombras sin borrarlas. |
| **Contraluz** | Detrás del sujeto, alta | 100-250 % | Fría o de color | Perfila la silueta y la separa del fondo. |

```python
def luz(nombre, tipo, energia, pos, color=(1, 1, 1), tam=1.0):
    d = bpy.data.lights.new(nombre, tipo); d.energy = energia; d.color = color
    if tipo == "AREA": d.size = tam
    if tipo in ("POINT", "SPOT"): d.shadow_soft_size = tam
    o = bpy.data.objects.new(nombre, d); scene.collection.objects.link(o); o.location = pos
    o.rotation_euler = (Vector(objetivo) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()  # apuntar
    return o
luz("Principal", "AREA", 220, (3, -3, 4), (1.0, 0.95, 0.88), 1.5)
luz("Relleno",   "AREA",  50, (-4, -2, 2), (0.8, 0.88, 1.0), 4.0)
luz("Contra",    "SPOT", 600, (0, 4, 3.5), (0.7, 0.8, 1.0), 0.2)
```

Las fuerzas están en vatios. Para un sujeto de unos 2 m a 4-5 m de distancia, la luz principal va de 150 a 400 W. Si la imagen sale quemada (blanca y sin detalle), baja la principal antes de tocar nada más.

### 3.2 Recetas de ambiente
| Ambiente | Cómo |
|---|---|
| **Día exterior** | Luz `SUN` fuerza 3-5, ángulo 0.5°, y mundo azul claro con fuerza 1. |
| **Atardecer** | `SUN` bajo (10-15° sobre el horizonte), color (1, 0.55, 0.3), y relleno violeta suave. |
| **Noche / ciencia ficción** | Mundo casi negro (0.02, 0.025, 0.05), contraluz cian fuerte, y objetos emisivos como luz práctica. |
| **Estudio de producto** | Dos `AREA` grandes y suaves, suelo continuo (plano curvado) y fondo gris medio. |
| **Terror** | Una sola luz dura desde abajo, sin relleno, y niebla de volumen ligera (ojo: lenta). |

### 3.3 Mundo y HDRI
```python
world = bpy.data.worlds.new("Mundo"); scene.world = world
nt = world.node_tree; bg = nt.nodes["Background"]
bg.inputs["Strength"].default_value = 1.0
env = nt.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load("/ruta/cielo.hdr")        # HDRI CC0 de Poly Haven
nt.links.new(env.outputs["Color"], bg.inputs["Color"])
```
Un HDRI da luz y reflejos realistas de golpe. Solo se usan los que son CC0, como los de Poly Haven, y se guardan en la biblioteca local; no se descargan en cada render.

---

## 4. Sombras

- **Suavidad = tamaño de la luz.** Una `AREA` grande (`size`) o una `POINT`/`SPOT` con `shadow_soft_size` grande da sombras suaves. Una luz pequeña da sombras duras y dramáticas. En el `SUN`, la suavidad la controla `angle`.
- **Dirección:** una luz lateral marca volumen y una frontal aplana. Una luz baja alarga las sombras (atardecer, terror).
- **Contacto con el suelo:** sin suelo, el objeto parece flotar. Pon siempre un plano o activa el *shadow catcher* si se va a componer sobre otro fondo: `suelo.is_shadow_catcher = True` y `scene.render.film_transparent = True`.
- **Sombras demasiado negras:** sube el relleno o la fuerza del mundo. No quites la sombra.
- **Quitar la sombra de un objeto:** `obj.visible_shadow = False` (útil para objetos emisivos).

---

## 5. Cámara y composición

```python
cam_d = bpy.data.cameras.new("Camara"); cam_d.lens = 50          # 35 = amplio, 50 = natural, 85 = retrato
cam_d.dof.use_dof = True; cam_d.dof.focus_object = sujeto
cam_d.dof.aperture_fstop = 2.8                                    # más bajo = fondo más borroso
cam = bpy.data.objects.new("Camara", cam_d); scene.collection.objects.link(cam); scene.camera = cam
cam.location = (5.2, -5.6, 2.8)
cam.rotation_euler = (sujeto.location - cam.location).to_track_quat("-Z", "Y").to_euler()
```

- **Vertical para shorts:** `resolution_x, resolution_y = 1080, 1920`, sensor en modo `VERTICAL` y el personaje en el tercio superior. En `character_blender.py`, `stage()` ya calcula la distancia para que el sujeto quepa.
- **Regla de tercios:** no centres siempre. Deja aire hacia donde mira el sujeto.
- **Altura:** a la altura de los ojos es neutro. Desde abajo engrandece (héroe, villano) y desde arriba empequeñece.
- **Gestión de color:** `view_transform = "AgX"` con `look = "AgX - Medium High Contrast"`. AgX es el estándar de Blender 5 y no quema los colores saturados.

---

## 6. Efectos y postproducción (compositor)

En Blender 5 el compositor es un **grupo de nodos** que se asigna a la escena. Así se hace:

```python
comp = bpy.data.node_groups.new("Efectos", "CompositorNodeTree")
comp.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
capa  = comp.nodes.new("CompositorNodeRLayers")
glare = comp.nodes.new("CompositorNodeGlare")
glare.inputs["Type"].default_value = "Bloom"                # Bloom, Streaks, Fog Glow, Ghosts…
glare.inputs["Threshold"].default_value = 1.0               # solo brilla lo que pasa de 1
glare.inputs["Strength"].default_value = 0.6
lente = comp.nodes.new("CompositorNodeLensdist")
lente.inputs["Dispersion"].default_value = 0.01             # aberración cromática sutil
salida = comp.nodes.new("NodeGroupOutput")
comp.links.new(capa.outputs["Image"], glare.inputs["Image"])
comp.links.new(glare.outputs["Image"], lente.inputs["Image"])
comp.links.new(lente.outputs["Image"], salida.inputs["Image"])
scene.compositing_node_group = comp
scene.render.compositor_device = "CPU"                      # ¡OBLIGATORIO! Sin esto, crash.
```

| Efecto | Nodo | Uso |
|---|---|---|
| Brillo de neón y magia | `Glare` (Bloom / Fog Glow) | Con objetos emisivos. |
| Destellos en estrella | `Glare` (Streaks) | Metal y joyas. |
| Lente de cine | `Lensdist` (Dispersion) | Toque cinematográfico; máximo 0.02. |
| Viñeta | `CompositorNodeEllipseMask` + `CompositorNodeBlur` + `ShaderNodeMix` (data_type `RGBA`, blend_type `MULTIPLY`) | Dirige la mirada al centro. En Blender 5 el Mix del compositor es `ShaderNodeMix`. |
| Corrección de color | `CompositorNodeColorBalance`, `CompositorNodeHueSat`, `CompositorNodeCurveRGB` | Ambiente cálido o frío. |
| Desenfoque | Mejor con el DOF de la cámara (§5) que en el compositor. | — |

Los efectos de escena que no son del compositor son estos:
- **Niebla o rayos de luz:** un cubo grande con *Principled Volume* (densidad 0.02-0.05). Es lento: úsalo solo en imágenes fijas.
- **Desenfoque de movimiento:** `scene.render.use_motion_blur = True`, solo en animación.

---

## 7. Animación

### 7.1 Fotogramas clave
```python
scene.frame_start, scene.frame_end, scene.render.fps = 1, 48, 24
obj.rotation_euler = (0, 0, 0);                obj.keyframe_insert("rotation_euler", frame=1)
obj.rotation_euler = (0, 0, math.radians(180)); obj.keyframe_insert("rotation_euler", frame=48)
scene.frame_set(12)   # para renderizar un fotograma concreto
```

- **Interpolación:** por defecto es *Bezier*, que arranca y frena suave. Para un giro continuo sin frenazos usa `LINEAR`.
- **Principios básicos:** anticipación (un pequeño movimiento atrás antes de saltar), estirar y encoger en los impactos, y movimientos en arco, no en línea recta.
- **Personajes del kit:** traen sus acciones (Idle, Walk, Run, Wave, Dance…) guardadas en pistas NLA. Se elige con el parámetro `animacion` y `fase` (de 0 a 1) para escoger el momento. Mira `pose()` en `character_blender.py`.
- **Blender 5 usa acciones con *slots*:** al asignar una acción hay que asignar también su slot: `animation_data.action = act` y `animation_data.action_slot = act.slots[0]`.

### 7.2 Coste y cuándo animar
- Calcula antes de lanzar: **fotogramas × segundos por fotograma**. 3 s a 24 fps son 72 fotogramas; a 24 s cada uno, ~30 min en el Kali. Avisa al usuario del tiempo y pide confirmación.
- Para abaratar:
  - Baja a 12 fps para ciclos estilizados.
  - Usa 8-12 muestras con denoise y 720p.
  - Quita el volumen y el cristal.
  - Reparte los fotogramas entre varios nodos con Blender (cada uno un rango).
- Renderiza a PNG por fotograma (`####.png`), no directamente a vídeo. Si un nodo se para, se reanuda desde el último fotograma. El montaje final lo hace FFmpeg (PS4).

---

### 7.3 Actuación: que el personaje parezca vivo

Lo que separa una animación buena de una mala no es el modelo, es **el peso y la intención**. Un cuerpo
tiene masa: tarda en arrancar, tarda en parar, y cada parte llega un poco después que la anterior.
Código listo para usar: `character_acting.py` (se ejecuta dentro de Blender junto a `character_blender.py`).

**Principios que siempre se aplican**
- **Anticipación**: antes de una acción, un pequeño movimiento contrario (agacharse antes de saltar,
  echar el brazo atrás antes de lanzar). 3-6 fotogramas a 24 fps.
- **Acelerar y frenar (ease in/out)**: nada se mueve a velocidad constante, salvo lo mecánico.
- **Seguimiento (follow-through)**: pelo, capa, brazos y cabeza llegan 2-3 fotogramas después que la cadera.
- **El movimiento nace en la cadera**: primero la pelvis, luego el tronco, luego brazos y cabeza.
- **Exagera un poco**: en pantalla pequeña (shorts) un 10-20 % más de lo real se lee mejor.

**Andar y correr (24 fps)**

| | Ritmo | Ciclo de 2 pasos | Rasgo clave |
|---|---|---|---|
| Andar normal | 100-120 pasos/min | ~24-28 fotogramas | siempre un pie en el suelo; la cadera baja en el apoyo |
| Correr | 160-180 pasos/min | ~16 fotogramas | fase de vuelo (ningún pie toca); tronco inclinado delante |
| Sprint | 180-200 pasos/min | ~12-14 fotogramas | rodillas altas, brazos a 90° muy activos |

**Cojera (marcha antiálgica)**: el cuerpo evita cargar la pierna que duele.
- El pie malo está **menos tiempo** en el suelo (≈38 % del ciclo frente al 62 % del bueno): paso corto y rápido con el malo.
- En el apoyo malo **el tronco se vuelca sobre esa pierna** (para acercar el peso y descargar la cadera) y la cadera baja.
- **Rodilla rígida** en la pierna mala; el brazo contrario se abre para equilibrar; la cabeza busca el horizonte.
- Corriendo cojo no hay fase de vuelo limpia: el sano empuja y el malo "toca y suelta".

**Variaciones por edad, estado y emoción** (estilos de `character_acting.STYLES`)

| Estilo | Velocidad | Cuerpo |
|---|---|---|
| `mayor` | 1,45× más lento | encorvado, rodillas dobladas, pasos cortos, mirada que compensa |
| `cansado` | 1,6× | tronco caído, la cabeza rebota en cada paso, brazos colgando |
| `triste` | 1,4× | cabeza gacha, hombros caídos, poca oscilación de brazos |
| `alegre` | 0,85× (más rápido) | pecho fuera, barbilla arriba, rebote en cada paso |
| `enfadado` | 0,9× | tronco embistiendo hacia delante, hombros tensos, pisadas fuertes |
| `sigilo` | 1,5× | muy agachado, rodillas flexionadas, pasos largos y lentos |
| `cojera` | 1,35× | lo descrito arriba |

Cómo se usa con un personaje del kit (andar base `Walk`, `Walking_A`, `Running_A`…):

```python
import character_blender as cb, character_acting as ca
cb.clean_scene(); cb.import_any("personaje.glb"); arm = cb.armature_of_scene(); cb.fix_materials()
base = ca.walk_action(arm)                 # busca el andar del rig
nueva = ca.bake_style(arm, base, "cojera") # graba "Walk_cojera" (ciclo cerrado, sin salto)
cb.pose(arm, nueva, 0.3)                   # un fotograma fijo… o renderiza el rango para el vídeo
```
Para inventar un estilo nuevo, añade una entrada a `STYLES` con giros `(hueso, eje, grados, onda)`:
ejes `adelante`/`lado`/`arriba` del personaje; ondas `fijo`, `apoyo_i`, `apoyo_d`, `rebote` (2 veces por ciclo), `balanceo`.

**Caídas: personas**
- La gravedad manda: desde la altura de la cadera (~1 m) el golpe llega en **t = √(2h/g) ≈ 0,45 s ≈ 11 fotogramas**.
- Una persona que se desploma **pivota sobre los pies** como un péndulo invertido: lenta al principio, rápida al final
  (0,8-1 s en total). Nunca gira sobre el ombligo.
- **Reflejos**: brazos adelante para frenar, cabeza atrás para proteger la cara, una rodilla cede antes que la otra.
- **Impacto**: el cuerpo se aplasta un poco, rebota 1-2 fotogramas (lo que más pesa, el tronco, rebota menos) y se queda quieto.
  Lo suelto (pelo, brazos, capa) sigue moviéndose 2-4 fotogramas más.
- Tropezón: el pie se queda, el tronco sigue → la caída es hacia delante. Resbalón: el pie se va hacia delante → caída de espaldas.
- Desmayo: primero se doblan las rodillas (cae casi vertical), luego el tronco.

**Caídas: animales**
- Cuadrúpedos: casi nunca caen de frente; **se van de lado** al fallar las patas de un lado (usa `direction="izquierda"`/`"derecha"`).
- Un animal pequeño cae más rápido en proporción y rebota más; uno grande "se derrumba" con lentitud y sin rebote.
- Los gatos giran en el aire y caen de pie; un perro que tropieza mete la cabeza y rueda.

```python
cb.pose(arm, "Idle", 0.2)                          # parte de una pose de pie
ca.fall(arm, cb.roots(), fase, direction="adelante")   # fase 0→1: 0,7 = impacto, después rebote y reposo
```
`fall()` vale para un fotograma fijo; para un vídeo, recórrelo fotograma a fotograma (fase = f/total) y graba claves.
Si el rig trae `Death`/`Defeat`, úsalo como base y añade encima el timing de arriba.

**Gaits de cuadrúpedos**: paso (4 tiempos, siempre 3 patas apoyadas) → trote (diagonales a la vez) → galope (fase de vuelo,
la columna se encoge y se estira). El perro del kit solo trae `Idle` y `Walking`: para correr, acelera el ciclo y estira la columna.

**Límites del equipo**: los estilos se graban en una acción nueva (barato: segundos). Renderizar un ciclo completo son
~25-40 fotogramas × ~24 s; pide un fotograma fijo salvo que el vídeo lo necesite.

## 8. Ajustes de render para equipos modestos

```python
r = scene.render
r.engine = "CYCLES"; scene.cycles.device = "CPU"
scene.cycles.samples = 24; scene.cycles.use_denoising = True    # el denoise permite muy pocas muestras
scene.cycles.max_bounces = 4                                    # menos rebotes = más rápido
scene.render.compositor_device = "CPU"
r.filepath = "/ruta/absoluta/salida.png"
bpy.ops.render.render(write_still=True)
```

Si va lento, por este orden:
1. Baja la resolución.
2. Baja las muestras.
3. Baja los rebotes.
4. Quita el volumen y el cristal.
5. Aplica `DECIMATE`.

Si el denoise falla en un nodo concreto, renderiza sin él y con más muestras, como ya hace `render_to()` en `character_blender.py`.

---

## 9. Lista de comprobación antes de entregar

- [ ] ¿El sujeto está bien iluminado (principal + relleno + contraluz) y se separa del fondo?
- [ ] ¿Toca el suelo o tiene sombra de contacto?
- [ ] ¿Ningún blanco quemado ni negro sin detalle? (AgX activado)
- [ ] ¿Encuadre correcto para el formato (vertical en los shorts)?
- [ ] ¿Efectos sutiles? Si se nota el efecto antes que el sujeto, sobra.
- [ ] ¿El tiempo de render es razonable y está avisado si es animación?
- [ ] ¿Todo es CC0 o hecho aquí?
