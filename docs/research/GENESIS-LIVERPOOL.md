# GÉNESIS Liverpool Engine — ¿Hasta dónde puede llegar una PS4 de 2013?

Bitácora de investigación — 10 de diciembre de 2026. Estado experimental, no validado para producción.

## Evidencia registrada en el laboratorio
- PS4 Fat CUH-10xx, Aeolia B1, AMD Jaguar 8 núcleos a 1,6 GHz, Liverpool 18 CU detectadas, 1152 shaders teóricos a 800 MHz (1,843 TFLOPS FP32 teóricos).
- Linux 7.1.7-Strawberry-General-FullLTO+, Mesa PS4 25.3.3, LLVM 21.1.6, libdrm-ps4 2.4.131. VRAM visible 1024 MiB, GTT 3449 MiB, RAM disponible total aproximadamente 6,7 GiB.
- OpenGL 4.6, Vulkan RADV y OpenCL Rusticl enumeran GPU. Enumeración no equivale a cómputo estable.
- Blender 4.5.17 EEVEE Next falla tanto con OpenGL como Vulkan; ring gfx timeout, GPU reset -110. Repetición desde tmpfs descarta el almacenamiento como explicación principal, no identifica causa definitiva.
- Ethernet sky2: aproximadamente 3590 interrupciones/s con unos 13 paquetes/s agregados en una medición; ksoftirqd/1 cerca de 100% de un núcleo. Causa pendiente.
- Temperatura en reposo observada alrededor de 65 °C, umbral reportado por ps4_fan 75 °C. Revisar refrigeración con servicio cualificado; conservar protecciones.
- Guardian local registra temperatura, VRAM/GTT y estado IDLE; utilización GPU no disponible. Probe OpenCL en C detecta 18 CU, cómputo aún sin validar.
- Copias de kernel e initramfs verificadas en almacenamiento externo; conservar originales y particiones Sony.

## Trabajo de software
Laboratorio Docker en Kali, snapshot Arch 2026-01-20, glibc 2.42, clang/LLVM 21.1.6, Meson 1.10.1, Ninja 1.13.2, Rust 1.92.0. Mesa upstream 25.3.3 con parche histórico PS4 y adaptación experimental de vertex fetch Liverpool/Gladius. Parche local reportado SHA256 e25ca67bdbd7de67d04dfc6b46e8d75829d135cd86a88145168601b6e477e97b; contenido no incluido en este commit.
Meson configuró correctamente dependencias; se indicó restringir drivers a RadeonSI, llvmpipe, softpipe y RADV y compilar con dos trabajos. Resultado final pendiente. Rusticl fase posterior. Usar -mtune=btver2 sin exigir ISA Jaguar a herramientas nativas del host. Verificar ABI de libdrm-ps4 antes de desplegar; instalación experimental separada, nunca sustituir bibliotecas originales sin validación.

## Referencias de investigación
- https://github.com/TheVorkMan/linux-rmux
- https://github.com/Leosupergamer/ps4-linux
- https://github.com/dionkill/ps4-video-archlinux (adaptaciones Mesa y libdrm; commit de vertex fetch 0198610)
- https://github.com/KhronosGroup/OpenCL-Headers
Los resultados de otras revisiones de PS4 no garantizan estabilidad en Aeolia.

## Hoja de ruta y criterios de aceptación
1. Compilar y verificar bibliotecas y dependencias; conservar logs y hashes.
2. Validar gráficos con escenas mínimas, supervisión térmica y parada ante fallos; registrar tiempos y errores.
3. Validar OpenCL con resultados numéricos comprobables.
4. Investigar interrupciones Ethernet y asignación de memoria sin alterar protecciones ni firmware original.
5. Medir render 2D/3D a 720p y 1080p, tiempos por fotograma y estabilidad sostenida.
6. Integrar agente autorizado con GÉNESIS Center: reposo inicial, órdenes explícitas del máster, telemetría, mapa de nodos, previsualización, pausa, correcciones y aprobación preflight.
7. Producir un episodio IA Game de 120 segundos: intro 3D 15 s, cartoon 85 s, cierre 3D 15 s, logo 5 s. Comparar calidad, tiempo y consumo. A 60 FPS son 7200 fotogramas; 10 s/fotograma equivalen a 20 h de render, hipótesis no benchmark. Evaluar también 24/30 FPS.

## La pregunta abierta
¿Podrá una consola de 2013 convertirse en un nodo audiovisual dirigido por IA, aprovechando de forma estable sus 18 CU y 8 núcleos CPU? ¿Cuánto tardará en producir su primer cortometraje completo? La respuesta queda pendiente de las pruebas, no de promesas.
