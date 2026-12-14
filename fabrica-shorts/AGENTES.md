# Agentes GÉNESIS: cómo trabajan

La fuente única es `agent_roles.py`: la leen el máster (panel → **Agentes**, `GET /api/studio/agents`) y
cada nodo (instrucciones de su IA local). Cambiar un rol o una regla = editar ese archivo y ejecutar
`scripts/publish-agent.sh`; los nodos se actualizan solos en ≤5 min.

## Reparto
| Rol | Equipo | Tareas |
|---|---|---|
| Cerebro máster | Packard Bell (Kali) | divide encargos, elige nodo por capacidad medida, revisa |
| Render | PS4 Render, PCs senior | `video`, `render` (FFmpeg 1080x1920 30 fps; PS4 para a 75 °C) |
| Voz y recursos | PCs senior, móviles ≥5 GB | `audio`, `assets`, `node_audio/image/video` |
| Guion | nodos con Ollama | `script`, `text`, `metadata`, `marketing`, `social` |
| Taller 3D | el equipo que tiene la impresora | `model_3d`, `slice_3d`, `render_3d`, `print_3d`, `print_3d_control`, `print_doc` |

Reglas comunes: solo trabajo propio, comprobar herramienta antes de empezar, subir el resultado al máster,
telemetría en cada latido, errores en una frase, **nunca publicar, gastar ni borrar sin aprobación**, no inventar datos.

## Taller 3D: FlashForge Adventurer 5M (un color, boquilla 0,4 mm, 220×220×220 mm)
1. En la impresora: Ajustes → Red → **modo solo LAN**; apunta IP, número de serie y *check code*.
2. Arranca el agente en un equipo de la misma red con
   `FLASHFORGE_IP=… FLASHFORGE_SERIAL=… FLASHFORGE_CHECK_CODE=…` (sin USB: va por la API LAN, puerto 8898).
3. Herramientas opcionales del mismo nodo: `prusa-slicer` (laminado; sin `SLICER_PROFILE` usa el perfil
   base PLA de la 5M, vigila la primera impresión), `openscad` + Ollama (diseño desde texto), `blender`
   (vista previa en imagen o vídeo de 360°).

Flujo: **Diseñar pieza con IA** → STL → vista previa → laminar → la persona pulsa imprimir. La impresión
nunca arranca sola; si la impresora está ocupada se rechaza. Pausar/reanudar/cancelar desde el panel.
