# Personajes 3D en GÉNESIS: guía para los agentes

Esta guía explica cómo se hace un personaje 3D y cómo crear personajes nuevos de cualquier estilo con lo que tiene
GÉNESIS: Blender 5.x en modo consola (`blender -b`), render **Cycles por CPU** y una CPU sin AVX. No hay GPU con
OpenGL moderno, así que EEVEE y Workbench no sirven, y la IA local no genera mallas ni imágenes. Todo se hace con
geometría, esqueleto, materiales y luz.

Regla de coste: un render fijo de 360x640 a 16 muestras tarda unos 15–40 s. Un fotograma de animación tarda
12–15 s a 640x360, así que un clip de 5 s a 24 fps son unos 25 min. **Primero una imagen fija y, solo si la persona
lo pide, animación corta.**

---

Para la escena (luces, sombras, materiales, cámara, efectos y animación) ver [BLENDER_AGENTES.md](./BLENDER_AGENTES.md).

## 1. El proceso de un personaje (de la nada a la imagen)

| Paso | Qué es | En Blender | Qué mirar |
|---|---|---|---|
| 1. Forma (modelado) | La malla: vértices, aristas y caras | Modelado poligonal, esculpido o kit | Pocas caras (de 1 000 a 20 000), escala real en metros, de pie sobre z=0 y mirando a -Y |
| 2. Topología (retopo) | Ordenar la malla para que se doble bien | Remesh, Decimate, Quadriflow, Shrinkwrap | Bucles de aristas en codos, rodillas, hombros y boca |
| 3. UV y materiales | Color y acabado | Principled BSDF, textura o colores planos | Materiales con nombres claros (`Skin`, `Hair`, `Clothes`…) para poder recolorear |
| 4. Esqueleto (rig) | Huesos que mueven la malla | Armature, Rigify, pesos automáticos | Huesos `Head`, `Hand.L/R`, `Foot.L/R`… y la malla sigue a los huesos sin romperse |
| 5. Pose / animación | Posición de los huesos en el tiempo | Acciones (`Idle`, `Walk`, `Wave`…) | Una acción por gesto; para un render fijo basta un fotograma |
| 6. Cámara, luz y render | La imagen final | Cámara de 50 mm, tres luces, Cycles CPU | El personaje llena unos 2/3 de la altura; fondo de color o transparente |

## 2. Camino rápido: el kit CC0 (lo que usa el agente)

En `salida/biblioteca/personajes-3d/` hay unos 85 personajes **CC0** (dominio público, uso comercial sin atribución),
todos con esqueleto y animaciones. Están ordenados por estilo y descritos en `catalogo.json`, donde cada uno tiene sus
huesos, sus animaciones y sus partes de color.

| Estilo | Qué hay | Fuente |
|---|---|---|
| `lowpoly` | 32 humanos con oficio o disfraz: médica, chef, pirata, vaquero, ninja, vikingo, obrero, zombi… | Quaternius, Ultimate Animated Character Pack |
| `fantasia` | Guerrero, hechicero, arquera, pícaro, clérigo y monje, con textura pintada | Quaternius, RPG Characters |
| `cartoon` | Caballero, maga, bárbaro y pícaros; 4 esqueletos (26 animaciones cada uno) | KayKit Adventurers / Skeletons |
| `robot` | 4 mechas con dedos (unas 20 animaciones) | Quaternius, Animated Mech Pack |
| `criatura` | Alien, cíclope, demonio, fantasma, yeti, dragón, slime, Cthulhu… | Quaternius, Cute / Animated Monsters |
| `animal` | Perro, gato, lobo, águila, caballo, vaca, oveja, llama, panda… | Quaternius, Farm Animals / Animal Pack 2 |
| `blocky` | Muñecos de bloques tipo juguete (27 animaciones) | Kenney, Blocky Characters |
| `realista` | Humanos con proporciones reales | MPFB (sección 4) |

**Cómo elige el agente** (`character_kit.py`):
1. `choose_base(frase)` puntúa las etiquetas en español de cada personaje (pirata, médica, robot, dragón…) y su estilo.
2. `variation(frase, base)` traduce la frase a parámetros de render:
   - pose: «saludando», «bailando», «corriendo», «sentado», «atacando», «victoria»… pasan a la animación que exista;
   - colores por partes: «ropa roja», «pelo rubio/negro», «armadura dorada». Si el personaje usa textura, se usa
     `matiz` para girar toda la gama de color;
   - proporciones: «cabezón/chibi» da cabeza x1.35; «gordo/fornido» y «delgado» cambian el ancho; «alto» y «bajito» la altura;
   - cámara: «de frente», «de perfil», «de espaldas»; formato vertical (por defecto), horizontal o cuadrado;
   - fondo: noche, día, atardecer, bosque, espacio, terror, playa, blanco o transparente.
3. El máster manda `render_3d` con `character={…}` al nodo con Blender. El nodo ejecuta
   `character_blender.py render` y devuelve un PNG.
4. Para editar («ahora que baile», «ponle la ropa azul», «otro personaje: un robot») se crea una versión nueva y
   se puede deshacer.

Parámetros admitidos (el nodo filtra cualquier otro): `animacion`, `fase` (0–1, momento de la acción),
`colores` {parte: "#rrggbb"}, `matiz` (-1..1), `saturacion`, `cabeza`, `ancho`, `alto` (0.5–2),
`angulo`, `fondo`, `color_suelo`, `suelo`, `transparente`, `ancho_px`, `alto_px` (≤1920), `muestras` (4–128) y `margen`.

## 3. Crear personajes NUEVOS modelando (sin kit)

Cuando ningún personaje del kit sirve, se construye uno. Todo se puede hacer desde un script `bpy` sin pantalla.

### 3a. Modelado por bloques (rápido y fiable en consola)
Es la base de los estilos low-poly, cartoon y robot.
1. **Primitivas**: `bpy.ops.mesh.primitive_uv_sphere_add` (cabeza), `primitive_cylinder_add` (cuello, brazos, piernas),
   `primitive_cube_add` (torso, manos) y `primitive_cone_add` (sombreros, orejas, cuernos). Se colocan en metros: un
   humano mide unos 1,75 m, la cabeza es 1/7 de la altura y los hombros 1/4.
2. **Darles forma**: escala no uniforme, `bmesh.ops.bevel` (biselar), `bmesh.ops.subdivide_edges`, y mover
   vértices con fórmulas (ensanchar la cadera, afinar la cintura).
3. **Simetría**: se modela media figura (x ≥ 0) y se añade el modificador `MIRROR`.
4. **Suavizado**: el modificador `SUBSURF` (nivel 1–2) da el aspecto cartoon, sin subsurf queda low-poly. Después
   `bpy.ops.object.shade_smooth()` o `shade_flat()`.
5. **Unir piezas**: con `bpy.ops.object.join()` se juntan en una malla. Si se quiere una piel continua, se usa el
   modificador `REMESH` (modo `VOXEL`, `voxel_size` 0,01–0,02 m), que funde las piezas en una sola.

### 3b. Esculpido (formas orgánicas: caras, músculos, criaturas)
El esculpido se trabaja como arcilla: muchos polígonos y pinceles que empujan la superficie.
1. **Base**: una esfera o el resultado del 3a, unido con `REMESH` en voxel para tener una malla densa y uniforme.
2. **Resolución**: Multires (`MULTIRES` + `subdivide`) o Dyntopo (topología dinámica: añade detalle donde se pinta).
3. **Pinceles clave**:
   - Clay Strips: añade volumen (músculos, mejillas);
   - Grab: mueve masas grandes (alargar una oreja o un hocico);
   - Inflate: hincha;
   - Crease: hace surcos (párpados, arrugas);
   - Smooth: suaviza;
   - Snake Hook: estira cuernos y tentáculos;
   - Pinch: afila bordes.
   Siempre con simetría X activada.
4. **Esculpir desde un script**: en modo consola no hay ratón, pero se puede «esculpir por fórmula». Se recorren
   los vértices con `bmesh` y se desplazan con funciones suaves: gaussianas para bultos, desplazamiento por la normal
   para hinchar y ruido (`mathutils.noise`) para piel rugosa. Otra opción es el modificador `DISPLACE` con una
   textura de nubes o Voronoi. Así se hacen narices, cejas, panzas o escamas de forma reproducible.
5. **Retopología**: una escultura tiene demasiados polígonos para animarla y renderizarla en CPU.
   - Rápido: modificador `DECIMATE` (ratio 0,05–0,2) o `bpy.ops.object.quadriflow_remesh(target_faces=4000)`.
   - Fino: una malla limpia ajustada encima con `SHRINKWRAP`.
   - El detalle esculpido se puede «hornear» a un mapa de normales (Bake → Normals) y ponerlo en el material.
6. **UV y color**: `bpy.ops.uv.smart_project()`. Después, colores planos por zonas (un material por parte, con nombres
   claros) o un mapa pintado por fórmula. Para recolorear hay que nombrar los materiales `Skin`, `Hair`,
   `Clothes`, `Metal`, etc. (véase `SLOTS` en `character_blender.py`).

### 3c. Del objeto al personaje con esqueleto
1. **Esqueleto**:
   - Humanoide: Rigify (`bpy.ops.object.armature_human_metarig_add()`). Se ajustan los huesos a la malla y se
     genera el rig con `bpy.ops.pose.rigify_generate()`. Para exportar a glTF se usa el esqueleto de deformación
     (huesos `DEF-`).
   - Criaturas, animales y robots: esqueleto a mano con `armature.edit_bones.new(...)`, en cadena
     columna → cuello → cabeza y una cadena por pata, cola o ala.
   - Atajo: si la forma es humana, se reutiliza el esqueleto de un personaje del kit con proporciones parecidas y
     sus animaciones se aprovechan tal cual.
2. **Pesos**: se selecciona la malla y luego el esqueleto, y se hace
   `bpy.ops.object.parent_set(type="ARMATURE_AUTO")` (pesos automáticos). Hay que comprobar codos y rodillas en una
   pose extrema. Si la malla se rompe, se corrige la topología (más bucles) antes que los pesos.
3. **Robots y objetos rígidos**: no hacen falta pesos. Cada pieza se hace hija de su hueso con
   `parent_set(type="BONE")`, como los mechas del kit.
4. **Poses y acciones**: se crea una acción por gesto (`bpy.data.actions.new("Wave")`) y se ponen claves de rotación
   en 2–4 fotogramas. Para una imagen fija basta una pose.
5. **Guardar en el kit**:
   - se exporta a `.glb` (`export_animation_mode="ACTIONS"`);
   - se procesa con `character_blender.py convert` (normaliza la altura, limpia nombres, saca datos y miniatura);
   - se añade su entrada al catálogo con etiquetas en español;
   - y solo se guarda si es CC0 o creación propia.

### 3d. Recetas de estilo
| Estilo | Receta |
|---|---|
| Low-poly | Primitivas sin subsurf, `shade_flat`, 1 color por material, 500–3 000 caras |
| Cartoon / chibi | Cabeza 1/3 de la altura, ojos grandes, `SUBSURF` 2, colores saturados, contorno opcional (Solidify con normales invertidas y material negro) |
| Realista | MPFB (sección 4) + piel con subsurface 0,02–0,05, pelo con curvas; renders más lentos |
| Robot / mecha | Cubos y cilindros biselados, piezas rígidas hijas de huesos, metal (Metallic 0,8–1, Roughness 0,3–0,5) |
| Criatura | Esculpido por fórmula (bultos, cuernos con Snake Hook, piel con Displace), esqueleto propio |
| Animal | Cuadrúpedo: columna horizontal, 4 patas de 3 huesos, cola en cadena; partir de un animal del kit si existe |
| Voxel / bloques | Cubos alineados a una rejilla, sin suavizado, textura pixelada con filtro `Closest` |

## 4. Humanos realistas: MPFB (MakeHuman para Blender)
MPFB es la extensión oficial de MakeHuman para Blender. Crea humanos paramétricos (edad, peso, músculo, altura,
proporciones y etnia) con esqueleto y ropa. Lo que genera es **CC0**. No viene instalada: se añade desde
extensions.blender.org con la aprobación de la persona. Después se exporta a `.glb` y se procesa como el kit, con
`estilo` `realista`.

## 5. Límites y seguridad
- Solo modelos con licencia **CC0** o creados aquí. Nada de Mixamo ni de Sketchfab con otras licencias.
- Antes de renderizar, se respeta el guardián térmico del nodo (PS4: pausa a 75 °C).
- Si una petición pide animación larga, se avisa del tiempo estimado y se ofrece una imagen fija primero.
- Nunca se publica nada sin la aprobación de la persona en el panel.
