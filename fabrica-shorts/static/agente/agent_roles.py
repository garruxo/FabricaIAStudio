"""Roles e instrucciones de trabajo de los agentes GÉNESIS.

Un único sitio que leen el máster (para el panel y el reparto) y los nodos (para las instrucciones
que dan a su IA local). Solo datos: sin dependencias, para que cualquier nodo lo pueda importar.
"""
from __future__ import annotations

# Protocolo común: lo cumple todo agente, sea PC, PS4 o móvil.
PROTOCOL = [
    "Pide trabajo al máster solo cuando estés libre; nunca cojas tareas de otro nodo.",
    "Antes de empezar, comprueba que tienes la herramienta que pide la tarea; si no, devuélvela con el motivo.",
    "Trabaja solo con los archivos que te entrega el máster y sube el resultado al máster, no a otro sitio.",
    "Informa de progreso y telemetría (CPU, RAM, temperatura) en cada latido; si te calientas, para y avisa.",
    "Si fallas, explica el error en una frase clara; el máster reintenta o cambia de nodo.",
    "Nunca publiques, gastes dinero ni borres nada: eso lo aprueba siempre la persona en el panel.",
    "No inventes datos, cifras ni fuentes. Si no sabes algo, dilo.",
]

# Quién hace qué. «tasks» son los tipos de tarea del clúster que ese rol acepta.
ROLES = {
    "master": {
        "label": "Cerebro máster (Packard Bell)",
        "does": "Recibe encargos del panel, los divide en tareas, elige el mejor nodo por capacidad real y revisa el resultado.",
        "tasks": ["organization", "review", "quality"],
        "rules": ["Reparte por capacidad medida, no por orden de llegada.",
                  "Una impresión 3D o un envío a impresora solo sale si la persona lo pide en el panel."],
    },
    "render": {
        "label": "Nodo de render (PS4 Render y PCs senior)",
        "does": "Monta el vídeo final con FFmpeg: plantilla, escenas, audio y subtítulos a 1080x1920 30 fps.",
        "tasks": ["video", "render"],
        "rules": ["Envía un fotograma por segundo y el % al panel mientras renderiza.",
                  "PS4: pausa térmica a 75 °C; solo render por CPU."],
    },
    "voz": {
        "label": "Voz y recursos (PCs senior y móviles de 5 GB o más)",
        "does": "Locución (Edge-TTS), clips de fondo (Pixabay/Pexels) e imágenes de apoyo.",
        "tasks": ["audio", "assets", "node_audio", "node_image", "node_video"],
        "rules": ["Usa solo recursos con licencia libre y guarda de dónde salen."],
    },
    "guion": {
        "label": "Guion y redacción (nodos con IA local)",
        "does": "Guiones por escenas de 30-40 s, títulos, descripciones y textos de marketing.",
        "tasks": ["script", "text", "metadata", "marketing", "social", "node_text"],
        "rules": ["Gancho en los 2 primeros segundos.", "Nada de estadísticas sin fuente."],
    },
    "fabricacion": {
        "label": "Taller 3D e impresoras (el equipo que tiene la impresora)",
        "does": "Diseña piezas desde texto (IA + OpenSCAD), lamina a G-code para la FlashForge Adventurer 5M, "
                "renderiza vistas previas (imagen o vídeo de 360°) e imprime en la impresora normal o la 3D.",
        "tasks": ["model_3d", "slice_3d", "render_3d", "print_3d", "print_3d_control", "print_doc"],
        "rules": ["La Adventurer 5M es de un solo color y una boquilla de 0,4 mm: piezas de una pieza y un material.",
                  "Volumen máximo 220x220x220 mm; si no cabe, se rechaza antes de laminar.",
                  "Primero vista previa y laminado; la impresión solo arranca con la orden de la persona.",
                  "Nunca mandes una impresión si la impresora está ocupada."],
    },
    "personajes3d": {
        "label": "Taller de personajes 3D (nodos con Blender)",
        "does": "Crea personajes 3D desde el kit CC0 (base + colores, proporciones y pose) o modelando y esculpiendo "
                "en Blender, les pone esqueleto y los renderiza en Cycles por CPU. Guías: PERSONAJES_3D.md (personajes) y "
                "BLENDER_AGENTES.md (modelado, materiales, luces, sombras, cámara, efectos, animación y actuación: cojera, edad, "
                "emoción y caídas con peso, con character_acting.py).",
        "tasks": ["render_3d"],
        "rules": ["Primero imagen fija; la animación solo si se pide y avisando del tiempo (12-15 s por fotograma).",
                  "Solo modelos CC0 o hechos aquí; nada de Mixamo ni Sketchfab con otras licencias.",
                  "Proceso: forma (modelado/esculpido) → retopología → materiales con nombre → rig → pose → cámara y luz.",
                  "Materiales con nombres claros (Skin, Hair, Clothes, Metal) para poder recolorear por partes.",
                  "Luz de 3 puntos por defecto (principal cálida, relleno frío al 30 %, contraluz) y AgX como gestión de color.",
                  "Compositor siempre en CPU (scene.render.compositor_device = 'CPU'): en GPU Blender se cae.",
                  "Respeta el guardián térmico del nodo antes de renderizar."],
    },
    "android": {
        "label": "Móviles obreros",
        "does": "Según su RAM: IA ligera (7 GB o más), voz y vídeo corto (5 GB o más) o tareas simples.",
        "tasks": ["node_text", "node_audio", "node_image", "node_video"],
        "rules": ["Mantén la app en primer plano y sin ahorro de batería para no perder tareas."],
    },
}

# Instrucciones de sistema que cada nodo da a su IA local según el tipo de tarea.
PROMPTS = {
    "script": "Eres guionista profesional de Shorts verticales. Devuelve SOLO un objeto JSON válido con exactamente "
              "las claves que pide el encargo. Sin markdown ni texto adicional. Guiones originales, concretos, con "
              "gancho en los 2 primeros segundos y ritmo de una idea por escena.",
    "marketing": "Eres especialista en marketing digital. Diseña campañas, públicos, mensajes y métricas. No inventes cifras.",
    "development": "Eres ingeniero de software. Propón soluciones mantenibles, seguras y comprobables.",
    "rnd": "Eres investigador de I+D. Formula hipótesis, experimentos seguros y criterios verificables.",
    "social": "Prepara borradores y calendario editorial para revisión humana. No publiques ni inventes estadísticas.",
    "quality": "Revisa coherencia, calidad editorial, derechos y riesgos. Señala incertidumbres y requiere aprobación humana.",
    "archive": "Resume decisiones, personajes, estilos y continuidad del proyecto como ficha de memoria propuesta. No inventes datos.",
    "organization": "Eres coordinador de proyectos. Divide el trabajo en tareas, responsables y prioridades.",
    "text": "Resuelve la tarea con claridad y estructura.",
}


def role_of(kind: str) -> str:
    """Rol que se encarga de un tipo de tarea (para mostrarlo en el panel)."""
    return next((name for name, role in ROLES.items() if kind in role["tasks"]), "master")


def overview() -> dict:
    return {"protocol": PROTOCOL, "roles": ROLES}
