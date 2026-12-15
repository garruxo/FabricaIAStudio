"""Creación guiada de personajes 3D: el máster pregunta paso a paso y el usuario elige.

Se activa cuando la frase no dice cómo es el personaje («crea un personaje», «arma dos personajes»).
Si la frase ya trae detalles («un hombre cojeando»), se sigue el camino de siempre, sin preguntas.
Las respuestas se convierten en una base del kit y en una frase que entiende character_kit.variation,
así la creación guiada y la escrita producen exactamente lo mismo.
"""
from __future__ import annotations

import re

import character_kit as ckit

NUMBERS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}
MAX_CHARACTERS = 5
FILLER = (r"oye|vale|porfa|por favor|crea(?:me)?|creame|crear|haz(?:me)?|hacer|genera(?:me)?|arma(?:me)?|monta(?:me)?|"
          r"disena(?:me)?|dibuja(?:me)?|quiero|necesito|me|nuevos?|nuevas?|personajes?|3d|tres d|un|una|unos|unas|uno|"
          r"dos|tres|cuatro|cinco|[0-9]+|de|del|el|la|los|las|y|para|mi|otro|otra|otros|otras|en|blender")

ASPECT = {   # tipo → [(etiqueta, id de la base en el kit)]
    "hombre": [("Casual", "casual-hombre"), ("Ejecutivo", "traje-hombre"), ("Cocinero", "chef"), ("Obrero", "obrero"),
               ("Soldado", "soldado"), ("Pirata", "pirata"), ("Vaquero", "vaquero"), ("Ninja", "ninja"),
               ("Vikingo", "vikingo"), ("Calvo", "calvo"), ("Zombi", "zombi")],
    "mujer": [("Casual", "casual-mujer"), ("Ejecutiva", "traje-mujer"), ("Médica", "medica"), ("Cocinera", "chef-mujer"),
              ("Obrera", "obrera"), ("Soldada", "soldada"), ("Pirata", "pirata-mujer"), ("Vaquera", "vaquera"),
              ("Ninja", "ninja-mujer"), ("Vikinga", "vikinga"), ("Kimono", "kimono"), ("Zombi", "zombi-mujer")],
    "mayor": [("Abuelo", "abuelo"), ("Abuela", "abuela"), ("Médico mayor", "medico-mayor")],
    "animal": [("Perro", "perro"), ("Gato", "gato"), ("Lobo", "lobo"), ("Caballo", "caballo"), ("Vaca", "vaca"),
               ("Cerdo", "cerdo"), ("Oveja", "oveja"), ("Panda", "panda"), ("Pingüino", "pinguino"), ("Pug", "pug")],
    "fantasia": [("Caballero", "caballero-dorado"), ("Caballera", "caballera"), ("Mago", "mago"), ("Bruja", "bruja"),
                 ("Elfo", "elfo"), ("Goblin", "goblin"), ("Guerrero", "guerrero"), ("Arquera", "arquera"),
                 ("Caballero cartoon", "caballero-cartoon"), ("Maga cartoon", "maga-cartoon"), ("Bárbaro cartoon", "barbaro-cartoon")],
    "criatura": [("Alien", "alien"), ("Dragoncito", "dragon-amarillo"), ("Dragón", "dragon"), ("Fantasma", "fantasma"),
                 ("Yeti", "yeti"), ("Demonio", "demonio"), ("Esqueleto", "esqueleto"), ("Slime", "slime"), ("Seta", "seta")],
    "robot": [("Robot George", "robot-george"), ("Robot Leela", "robot-leela"), ("Robot Mike", "robot-mike"),
              ("Robot Stan", "robot-stan"), ("Muñeco de bloques", "bloques-a")],
}
HUMANLIKE = ["hombre", "mujer", "mayor", "fantasia", "robot"]
ALL_TYPES = HUMANLIKE + ["animal", "criatura"]

# Cada opción es (etiqueta, palabras que se añaden a la frase). "" = me da igual / lo normal.
STEPS = [
    {"id": "tipo", "pregunta": "¿Qué personaje quieres?",
     "opciones": [("Hombre", "hombre"), ("Mujer", "mujer"), ("Persona mayor", "mayor"), ("Animal", "animal"),
                  ("Fantasía (caballeros, magos…)", "fantasia"), ("Criatura o monstruo", "criatura"), ("Robot", "robot")]},
    {"id": "aspecto", "pregunta": "¿Cómo es? Elige su aspecto u oficio."},   # opciones según el tipo (ASPECT)
    {"id": "animo", "pregunta": "¿Cómo está de ánimo?", "tipos": ALL_TYPES,
     "opciones": [("Normal", ""), ("Alegre", "alegre"), ("Triste", "triste"), ("Enfadado", "enfadado"),
                  ("Cansado", "cansado")]},
    {"id": "cuerpo", "pregunta": "¿Qué complexión tiene?", "tipos": HUMANLIKE + ["criatura"],
     "opciones": [("Normal", ""), ("Delgado", "delgado"), ("Flaco", "flaco"), ("Gordo", "gordo"), ("Fuerte", "fornido"),
                  ("Alto", "alto"), ("Bajito", "bajito"), ("Cabezón", "cabezon")]},
    {"id": "movimiento", "pregunta": "¿Qué está haciendo?", "tipos": HUMANLIKE + ["criatura"],
     "opciones": [("De pie", "quieto"), ("Andando", "andando"), ("Corriendo", "corriendo"),
                  ("Deportista (a la carrera)", "corriendo"), ("Cojeando", "cojo andando"), ("Con sigilo", "con sigilo"),
                  ("Saludando", "saludando"), ("Bailando", "bailando"), ("Saltando", "saltando"), ("Peleando", "peleando"),
                  ("Sentado", "sentado"), ("Se cae", "se cae"), ("Resbala", "resbala")]},
    {"id": "movimiento_animal", "pregunta": "¿Qué está haciendo?", "tipos": ["animal"],
     "opciones": [("De pie", "quieto"), ("Andando", "andando"), ("Corriendo", "corriendo"), ("Se cae", "se cae")]},
    {"id": "color", "pregunta": "¿De qué color es su ropa?", "tipos": ["hombre", "mujer", "mayor", "fantasia"],
     "opciones": [("Me da igual", ""), ("Roja", "ropa roja"), ("Azul", "ropa azul"), ("Verde", "ropa verde"),
                  ("Amarilla", "ropa amarilla"), ("Negra", "ropa negra"), ("Blanca", "ropa blanca"), ("Morada", "ropa morada")]},
    {"id": "fondo", "pregunta": "¿Qué fondo le pongo?", "tipos": ALL_TYPES,
     "opciones": [("Estudio", ""), ("Noche", "fondo de noche"), ("Día", "fondo de dia"), ("Bosque", "fondo de bosque"),
                  ("Playa", "fondo de playa"), ("Espacio", "fondo de espacio"), ("Sin fondo", "sin fondo")]},
]


def norm(text: str) -> str:
    return ckit.norm(text)


def wants_guide(raw: str) -> bool:
    """True si la frase pide un personaje pero no dice nada de cómo es."""
    rest = re.sub(r"\b(?:" + FILLER + r")\b", " ", re.sub(r"[^a-z0-9 ]", " ", norm(raw)))
    return not rest.strip()


def count(raw: str) -> int:
    t = norm(raw)
    m = re.search(r"\b([0-9]+|un|una|uno|dos|tres|cuatro|cinco)\s+(?:nuevos?\s+|nuevas?\s+)?personajes?\b", t)
    n = (int(m.group(1)) if m.group(1).isdigit() else NUMBERS[m.group(1)]) if m else 1
    return max(1, min(n, MAX_CHARACTERS))


def ready_ids() -> set[str]:
    items = ckit.catalog()
    return {c["id"] for c in items if c.get("listo", True)} or {c["id"] for c in items}   # como choose_base


def steps() -> list[dict]:
    """Preguntas para el panel. Solo se ofrecen bases que este máster tiene preparadas."""
    ready = ready_ids()
    aspect = {tipo: [{"etiqueta": label, "valor": base} for label, base in items if base in ready]
              for tipo, items in ASPECT.items()}
    out = []
    for step in STEPS:
        if step["id"] == "tipo":
            opts = [{"etiqueta": l, "valor": v} for l, v in step["opciones"] if aspect.get(v)]
            out.append({"id": "tipo", "pregunta": step["pregunta"], "opciones": opts})
        elif step["id"] == "aspecto":
            out.append({"id": "aspecto", "pregunta": step["pregunta"], "segun_tipo": aspect})
        else:
            out.append({"id": step["id"], "pregunta": step["pregunta"], "tipos": step["tipos"],
                        "opciones": [{"etiqueta": l, "valor": v} for l, v in step["opciones"]]})
    return out


def allowed(step_id: str, tipo: str) -> set[str]:
    step = next(s for s in STEPS if s["id"] == step_id)
    return {v for _, v in step["opciones"]} if tipo in step.get("tipos", ALL_TYPES) else set()


def compose(answers: dict) -> tuple[str, str]:
    """Respuestas → (id de la base, frase descriptiva). Solo se aceptan valores de la lista: nada libre."""
    tipo = str(answers.get("tipo", ""))
    bases = {b for _, b in ASPECT.get(tipo, [])} & ready_ids()
    if not bases:
        raise ValueError("Tipo de personaje desconocido.")
    base = str(answers.get("aspecto", ""))
    if base not in bases:
        base = next(b for _, b in ASPECT[tipo] if b in bases)
    words = []
    for step_id in ("animo", "cuerpo", "movimiento", "movimiento_animal", "color", "fondo"):
        value = str(answers.get(step_id, ""))
        if value and value in allowed(step_id, tipo):
            words.append(value)
    text = " ".join(words)
    if tipo == "mayor" and re.search(r"andando|corriendo", text) and "cojo" not in text:
        text += " persona mayor"        # las personas mayores andan como mayores
    return base, ("personaje " + text).strip()   # sin el nombre de la base: «Médico mayor» no debe leerse como andar de mayor
