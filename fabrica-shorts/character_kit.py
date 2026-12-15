"""Kit de personajes 3D de GÉNESIS: catálogo, elección de base y parámetros de variación.

Todos los personajes son CC0 (dominio público, uso comercial sin atribución) y vienen con esqueleto y animaciones.
El kit se descarga y prepara con scripts/kit_personajes.py; aquí solo hay datos y reglas, sin Blender, para que
lo pueda importar el máster (agente por comandos) y cualquier nodo.

Flujo: "crea un personaje pirata cartoon que salude" → elegir_base() busca la base más parecida del kit →
variacion() saca colores, proporciones, pose y cámara de la frase → el nodo con Blender lo renderiza
(character_blender.py render) en Cycles por CPU. Ver PERSONAJES_3D.md para la guía completa.
"""
from __future__ import annotations

import json
import os
import random
import re
import unicodedata
from pathlib import Path

KIT_DIR = Path(os.getenv("SALIDA_DIR", "./salida")).resolve() / "biblioteca" / "personajes-3d"
CATALOG = KIT_DIR / "catalogo.json"

# ── Fuentes CC0 (comprobadas: licencia CC0 en la web y en el License.txt de cada pack) ──
OGA = "https://opengameart.org/sites/default/files/"
SOURCES = {
    "uacp": {"autor": "Quaternius", "pack": "Ultimate Animated Character Pack", "web": "https://quaternius.com/packs/ultimatedanimatedcharacter.html",
             "zip": OGA + "ultimate_animated_character_pack_by_quaternius.zip", "base": "Ultimate Animated Character Pack - Nov 2019"},
    "rpg": {"autor": "Quaternius", "pack": "RPG Characters", "web": "https://quaternius.com/packs/rpgcharacters.html",
            "zip": OGA + "rpg_characters_-_nov_2020.zip", "base": "RPG Characters - Nov 2020"},
    "mech": {"autor": "Quaternius", "pack": "Animated Mech Pack", "web": "https://quaternius.com/packs/animatedmech.html",
             "zip": OGA + "animated_mech_pack_-_march_2021.zip", "base": "Animated Mech Pack - March 2021"},
    "cute": {"autor": "Quaternius", "pack": "Cute Animated Monsters", "web": "https://quaternius.com/packs/cutemonsters.html",
             "zip": OGA + "cute_animated_monsters_-_aug_2020.zip", "base": "Cute Animated Monsters - Aug 2020"},
    "monster": {"autor": "Quaternius", "pack": "Animated Monster Pack", "web": "https://quaternius.com/packs/animatedmonster.html",
                "zip": OGA + "Animated%20Monster%20Pack%20by%20%40Quaternius.zip", "base": "Animated Monster Pack by @Quaternius"},
    "farm": {"autor": "Quaternius", "pack": "Farm Animals", "web": "https://quaternius.com/packs/farmanimal.html",
             "zip": OGA + "Farm%20Animals%20by%20%40Quaternius.zip", "base": "Farm Animals by @Quaternius"},
    "animals2": {"autor": "Quaternius", "pack": "Animal Pack Vol.2", "web": "https://opengameart.org/content/animated-animales-low-poly",
                 "zip": OGA + "Animal%20Pack%20Vol.2%20by%20%40Quaternius.zip", "base": "Animal Pack Vol.2 by @Quaternius"},
    "kaykit_adv": {"autor": "Kay Lousberg (KayKit)", "pack": "KayKit Adventurers", "web": "https://kaylousberg.itch.io/kaykit-adventurers",
                   "itch": "kaylousberg/kaykit-adventurers", "base": "KayKit_Adventurers_2.0_FREE"},
    "kaykit_skel": {"autor": "Kay Lousberg (KayKit)", "pack": "KayKit Skeletons", "web": "https://kaylousberg.itch.io/kaykit-skeletons",
                    "itch": "kaylousberg/kaykit-skeletons", "base": "KayKit_Skeletons_1.1_FREE"},
    "kenney_blocky": {"autor": "Kenney", "pack": "Blocky Characters", "web": "https://kenney.nl/assets/blocky-characters",
                      "kenney": "blocky-characters", "base": ""},
}
KAYKIT_ANIMS = ["Animations/gltf/Rig_Medium/Rig_Medium_General.glb", "Animations/gltf/Rig_Medium/Rig_Medium_MovementBasic.glb"]

STYLES = {
    "lowpoly": "Humanos low-poly de colores planos (oficios y disfraces). Rápidos de renderizar.",
    "cartoon": "Estilizados tipo dibujo animado: cabeza grande, cuerpo corto, texturas pintadas a mano.",
    "fantasia": "Fantasía medieval: guerreros, magos, arqueros, clérigos, monjes.",
    "robot": "Robots y mechas con muchos huesos (dedos), buenos para ciencia ficción.",
    "criatura": "Monstruos y criaturas simpáticas o terroríficas: aliens, demonios, fantasmas, dragones, esqueletos.",
    "animal": "Animales de granja y salvajes con su propio esqueleto de cuadrúpedo o ave.",
    "blocky": "Personajes de bloques (estilo juguete/voxel), muy ligeros.",
    "realista": "Humanos con proporciones reales: se generan con MPFB (MakeHuman en Blender, salida CC0). Ver guía.",
}

# id, estilo, fuente, archivo (relativo a la base del pack), altura en m, nombre y etiquetas en español.
_K = [
    # Quaternius · humanos low-poly
    ("casual-hombre", "lowpoly", "uacp", "FBX/Casual_Male.fbx", 1.78, "Chico casual", "hombre chico joven casual calle normal"),
    ("casual-mujer", "lowpoly", "uacp", "FBX/Casual_Female.fbx", 1.68, "Chica casual", "mujer chica joven casual calle normal"),
    ("calvo", "lowpoly", "uacp", "FBX/Casual_Bald.fbx", 1.78, "Señor calvo", "hombre calvo adulto casual"),
    ("traje-hombre", "lowpoly", "uacp", "FBX/Suit_Male.fbx", 1.8, "Ejecutivo", "hombre traje ejecutivo oficina empresario negocios"),
    ("traje-mujer", "lowpoly", "uacp", "FBX/Suit_Female.fbx", 1.7, "Ejecutiva", "mujer traje ejecutiva oficina empresaria negocios"),
    ("medica", "lowpoly", "uacp", "FBX/Doctor_Female_Young.fbx", 1.68, "Médica", "mujer medica doctora hospital salud bata"),
    ("medico-mayor", "lowpoly", "uacp", "FBX/Doctor_Male_Old.fbx", 1.75, "Médico mayor", "hombre medico doctor anciano mayor hospital salud cientifico"),
    ("chef", "lowpoly", "uacp", "FBX/Chef_Male.fbx", 1.78, "Cocinero", "hombre chef cocinero cocina comida restaurante"),
    ("chef-mujer", "lowpoly", "uacp", "FBX/Chef_Female.fbx", 1.68, "Cocinera", "mujer chef cocinera cocina comida restaurante"),
    ("pirata", "lowpoly", "uacp", "FBX/Pirate_Male.fbx", 1.78, "Pirata", "hombre pirata barco mar tesoro capitan"),
    ("pirata-mujer", "lowpoly", "uacp", "FBX/Pirate_Female.fbx", 1.68, "Pirata (mujer)", "mujer pirata barco mar tesoro capitana"),
    ("vaquero", "lowpoly", "uacp", "FBX/Cowboy_Male.fbx", 1.8, "Vaquero", "hombre vaquero oeste cowboy sombrero"),
    ("vaquera", "lowpoly", "uacp", "FBX/Cowboy_Female.fbx", 1.7, "Vaquera", "mujer vaquera oeste cowgirl sombrero"),
    ("ninja", "lowpoly", "uacp", "FBX/Ninja_Male.fbx", 1.75, "Ninja", "hombre ninja japon artes marciales sigilo"),
    ("ninja-mujer", "lowpoly", "uacp", "FBX/Ninja_Female.fbx", 1.66, "Ninja (mujer)", "mujer ninja japon artes marciales sigilo"),
    ("vikingo", "lowpoly", "uacp", "FBX/Viking_Male.fbx", 1.85, "Vikingo", "hombre vikingo guerrero norte barba"),
    ("vikinga", "lowpoly", "uacp", "FBX/Viking_Female.fbx", 1.72, "Vikinga", "mujer vikinga guerrera norte"),
    ("kimono", "lowpoly", "uacp", "FBX/Kimono_Female.fbx", 1.65, "Mujer en kimono", "mujer kimono japon tradicional geisha"),
    ("caballero-dorado", "lowpoly", "uacp", "FBX/Knight_Golden_Male.fbx", 1.85, "Caballero dorado", "hombre caballero armadura dorado medieval rey"),
    ("caballera", "lowpoly", "uacp", "FBX/Knight_Golden_Female.fbx", 1.75, "Caballera dorada", "mujer caballera armadura dorada medieval reina"),
    ("soldado", "lowpoly", "uacp", "FBX/Soldier_Male.fbx", 1.8, "Soldado", "hombre soldado militar ejercito guerra"),
    ("soldada", "lowpoly", "uacp", "FBX/Soldier_Female.fbx", 1.7, "Soldada", "mujer soldado militar ejercito guerra"),
    ("obrero", "lowpoly", "uacp", "FBX/Worker_Male.fbx", 1.78, "Obrero", "hombre obrero trabajador construccion casco fabrica"),
    ("obrera", "lowpoly", "uacp", "FBX/Worker_Female.fbx", 1.68, "Obrera", "mujer obrera trabajadora construccion casco fabrica"),
    ("abuelo", "lowpoly", "uacp", "FBX/OldClassy_Male.fbx", 1.72, "Abuelo elegante", "hombre anciano abuelo mayor elegante viejo"),
    ("abuela", "lowpoly", "uacp", "FBX/OldClassy_Female.fbx", 1.62, "Abuela elegante", "mujer anciana abuela mayor elegante vieja"),
    ("bruja", "lowpoly", "uacp", "FBX/Witch.fbx", 1.68, "Bruja", "mujer bruja magia halloween sombrero escoba"),
    ("mago", "lowpoly", "uacp", "FBX/Wizard.fbx", 1.78, "Mago", "hombre mago magia hechicero barba tunica"),
    ("elfo", "lowpoly", "uacp", "FBX/Elf.fbx", 1.75, "Elfo", "elfo fantasia orejas bosque"),
    ("goblin", "lowpoly", "uacp", "FBX/Goblin_Male.fbx", 1.2, "Goblin", "goblin criatura verde fantasia duende"),
    ("zombi", "lowpoly", "uacp", "FBX/Zombie_Male.fbx", 1.78, "Zombi", "zombi muerto viviente terror halloween hombre"),
    ("zombi-mujer", "lowpoly", "uacp", "FBX/Zombie_Female.fbx", 1.68, "Zombi (mujer)", "zombi muerta viviente terror halloween mujer"),
    # Quaternius · fantasía (textura pintada)
    ("guerrero", "fantasia", "rpg", "FBX/Warrior.fbx", 1.8, "Guerrero", "guerrero espada luchador medieval rpg"),
    ("hechicero", "fantasia", "rpg", "FBX/Wizard.fbx", 1.78, "Hechicero", "mago hechicero magia baculo rpg"),
    ("arquera", "fantasia", "rpg", "FBX/Ranger.fbx", 1.72, "Arquera", "arquera arquero arco cazador bosque rpg mujer"),
    ("picaro", "fantasia", "rpg", "FBX/Rogue.fbx", 1.74, "Pícaro", "picaro ladron daga sigilo rpg"),
    ("clerigo", "fantasia", "rpg", "FBX/Cleric.fbx", 1.76, "Clérigo", "clerigo sacerdote curandero santo rpg"),
    ("monje", "fantasia", "rpg", "FBX/Monk.fbx", 1.75, "Monje", "monje artes marciales kung fu rpg"),
    # KayKit · cartoon
    ("caballero-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Knight.glb", 1.6, "Caballero cartoon", "caballero armadura medieval capa cartoon infantil"),
    ("maga-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Mage.glb", 1.6, "Maga cartoon", "maga mago magia cartoon infantil"),
    ("barbaro-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Barbarian.glb", 1.7, "Bárbaro cartoon", "barbaro guerrero fuerte cartoon infantil"),
    ("picara-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Rogue.glb", 1.55, "Pícara cartoon", "picara ladrona cartoon infantil"),
    ("encapuchado-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Rogue_Hooded.glb", 1.55, "Encapuchado cartoon", "encapuchado capucha asesino misterio cartoon"),
    ("arquera-cartoon", "cartoon", "kaykit_adv", "Characters/gltf/Ranger.glb", 1.58, "Arquera cartoon", "arquera arco cazadora cartoon infantil"),
    ("esqueleto-guerrero", "cartoon", "kaykit_skel", "characters/gltf/Skeleton_Warrior.glb", 1.6, "Esqueleto guerrero", "esqueleto guerrero huesos halloween no muerto cartoon"),
    ("esqueleto-mago", "cartoon", "kaykit_skel", "characters/gltf/Skeleton_Mage.glb", 1.6, "Esqueleto mago", "esqueleto mago huesos halloween no muerto cartoon"),
    ("esqueleto-picaro", "cartoon", "kaykit_skel", "characters/gltf/Skeleton_Rogue.glb", 1.55, "Esqueleto pícaro", "esqueleto picaro huesos halloween cartoon"),
    ("esqueleto-esbirro", "cartoon", "kaykit_skel", "characters/gltf/Skeleton_Minion.glb", 1.3, "Esqueleto esbirro", "esqueleto esbirro pequeño huesos halloween cartoon"),
    # Quaternius · robots
    ("robot-george", "robot", "mech", "FBX/George.fbx", 2.2, "Mecha George", "robot mecha maquina ciencia ficcion futuro"),
    ("robot-leela", "robot", "mech", "FBX/Leela.fbx", 2.0, "Mecha Leela", "robot mecha maquina ciencia ficcion futuro femenino"),
    ("robot-mike", "robot", "mech", "FBX/Mike.fbx", 2.3, "Mecha Mike", "robot mecha maquina ciencia ficcion futuro grande"),
    ("robot-stan", "robot", "mech", "FBX/Stan.fbx", 2.1, "Mecha Stan", "robot mecha maquina ciencia ficcion futuro"),
    # Quaternius · criaturas
    ("alien", "criatura", "cute", "FBX/Alien.fbx", 1.1, "Alien", "alien extraterrestre espacio ovni marciano"),
    ("alien-alto", "criatura", "cute", "FBX/Alien_Tall.fbx", 1.6, "Alien alto", "alien extraterrestre espacio alto delgado"),
    ("ciclope", "criatura", "cute", "FBX/Cyclops.fbx", 1.3, "Cíclope", "ciclope monstruo un ojo"),
    ("demonio", "criatura", "cute", "FBX/Demon.fbx", 1.3, "Demonio", "demonio diablo cuernos infierno"),
    ("fantasma", "criatura", "cute", "FBX/Ghost.fbx", 1.1, "Fantasma", "fantasma espiritu halloween terror"),
    ("yeti", "criatura", "cute", "FBX/Yeti.fbx", 1.6, "Yeti", "yeti abominable nieve monstruo peludo"),
    ("seta", "criatura", "cute", "FBX/Mushroom.fbx", 0.9, "Seta viviente", "seta hongo champiñon bosque"),
    ("dragon-amarillo", "criatura", "cute", "FBX/YellowDragon.fbx", 1.2, "Dragoncito", "dragon dragoncito pequeño simpatico"),
    ("cthulhu", "criatura", "cute", "FBX/Cthulhu.fbx", 1.4, "Cthulhu", "cthulhu pulpo tentaculos monstruo"),
    ("cactus", "criatura", "cute", "FBX/Cactus.fbx", 1.0, "Cactus viviente", "cactus planta desierto"),
    ("arbol-vivo", "criatura", "cute", "FBX/Tree.fbx", 1.5, "Árbol viviente", "arbol ent planta bosque"),
    ("dragon", "criatura", "monster", "FBX/Dragon.fbx", 2.0, "Dragón", "dragon alas fuego monstruo"),
    ("esqueleto", "criatura", "monster", "FBX/Skeleton.fbx", 1.75, "Esqueleto", "esqueleto huesos muerto terror"),
    ("slime", "criatura", "monster", "FBX/Slime.fbx", 0.6, "Slime", "slime baba gelatina monstruo"),
    ("murcielago", "criatura", "monster", "FBX/Bat.fbx", 0.7, "Murciélago", "murcielago vampiro noche"),
    # Quaternius · animales
    ("perro", "animal", "animals2", "FBX/Dog.fbx", 0.7, "Perro", "perro mascota animal can"),
    ("gato", "animal", "animals2", "FBX/Cat.fbx", 0.45, "Gato", "gato mascota animal felino"),
    ("lobo", "animal", "animals2", "FBX/Wolf.fbx", 0.9, "Lobo", "lobo animal salvaje bosque"),
    ("aguila", "animal", "animals2", "FBX/Eagle.fbx", 0.8, "Águila", "aguila pajaro ave"),
    ("caballo", "animal", "farm", "FBX/Horse.fbx", 1.7, "Caballo", "caballo granja animal"),
    ("vaca", "animal", "farm", "FBX/Cow.fbx", 1.5, "Vaca", "vaca granja animal leche"),
    ("oveja", "animal", "farm", "FBX/Sheep.fbx", 1.0, "Oveja", "oveja granja animal lana"),
    ("llama", "animal", "farm", "FBX/Llama.fbx", 1.8, "Llama", "llama alpaca granja animal"),
    ("cerdo", "animal", "farm", "FBX/Pig.fbx", 0.9, "Cerdo", "cerdo cochino granja animal"),
    ("pug", "animal", "farm", "FBX/Pug.fbx", 0.4, "Pug", "pug perro mascota animal"),
    ("cebra", "animal", "farm", "FBX/Zebra.fbx", 1.5, "Cebra", "cebra sabana animal africa"),
    ("pinguino", "animal", "cute", "FBX/Penguin.fbx", 0.9, "Pingüino", "pinguino ave polo"),
    ("panda", "animal", "cute", "FBX/Panda.fbx", 1.2, "Panda", "panda oso animal"),
    # Kenney · blocky
    ("bloques-a", "blocky", "kenney_blocky", "Models/GLB format/character-a.glb", 1.3, "Muñeco de bloques A", "bloques voxel juguete minecraft muñeco"),
    ("bloques-d", "blocky", "kenney_blocky", "Models/GLB format/character-d.glb", 1.3, "Muñeco de bloques D", "bloques voxel juguete muñeco"),
    ("bloques-h", "blocky", "kenney_blocky", "Models/GLB format/character-h.glb", 1.3, "Muñeco de bloques H", "bloques voxel juguete muñeco"),
    ("bloques-m", "blocky", "kenney_blocky", "Models/GLB format/character-m.glb", 1.3, "Muñeco de bloques M", "bloques voxel juguete muñeco"),
    ("bloques-r", "blocky", "kenney_blocky", "Models/GLB format/character-r.glb", 1.3, "Muñeco de bloques R", "bloques voxel juguete muñeco"),
]
KIT = [{"id": i, "estilo": e, "fuente": f, "archivo": a, "altura": h, "nombre": n, "etiquetas": t.split()} for i, e, f, a, h, n, t in _K]

# Frases → animación (se busca la primera que exista en ese personaje)
POSES = [
    (r"salud|hola|saludando", ["Wave", "Hello", "Interact", "Yes", "emote-yes", "Victory"]),
    (r"bail", ["Dance", "Victory", "Jump"]),
    (r"corr|carrera|huy", ["Run", "Running_A", "Running_B", "Gallop", "sprint", "Fast_Flying"]),
    (r"anda|camin|pase", ["Walk", "Walking_A", "Walking_B", "walk", "Flying"]),
    (r"salt", ["Jump", "Jump_Full_Short", "Jump_Idle", "jump"]),
    (r"sentad|sentar", ["SitDown", "Sitting", "sit", "Idle_Sitting"]),
    (r"atac|luch|golpe|pelea|espada", ["Sword_Slash", "Attack", "Punch", "Bite_Front", "attack-melee-right", "Kick", "Headbutt"]),
    (r"dispar|pistola", ["Shoot_OneHanded", "Gun_Shoot", "holding-right-shoot"]),
    (r"magi|hechiz|conjur", ["Spell1", "Spellcast_Shoot", "Staff_Attack", "Use_Item"]),
    (r"gana|victoria|celebr|feliz|alegr", ["Victory", "Yes", "Dance", "emote-yes", "Cheer"]),
    (r"triste|derrot|no\b|niega", ["Defeat", "No", "emote-no", "HitRecieve", "Hit_A"]),
    (r"muert|muere", ["Death", "Death_A", "die"]),
    (r"recog|coger", ["PickUp", "pick-up", "Interact"]),
    (r"quiet|reposo|de pie|normal|retrato|pose", ["Idle", "Idle_A", "idle", "Idle_Neutral"]),
]
COLORS = {
    "rojo": "#c0392b", "roja": "#c0392b", "azul": "#2e5fb8", "verde": "#2f8f46", "amarillo": "#e8c22a", "amarilla": "#e8c22a",
    "naranja": "#e67e22", "morado": "#7d3cb5", "morada": "#7d3cb5", "lila": "#a98bd6", "rosa": "#e87aa8", "negro": "#1b1b1f",
    "negra": "#1b1b1f", "blanco": "#eeeeee", "blanca": "#eeeeee", "gris": "#808080", "marron": "#6b4226", "dorado": "#d4a62a",
    "dorada": "#d4a62a", "plateado": "#c0c4cc", "plateada": "#c0c4cc", "turquesa": "#1abc9c", "celeste": "#7fc8f0", "granate": "#7b1f2a",
}
PARTS = {"ropa": r"ropa|traje|camisa|chaqueta|abrigo|vestido|tunica|capa", "pelo": r"pelo|cabello|barba|melena",
         "piel": r"piel|cara", "pantalon": r"pantalon|falda", "calzado": r"zapato|bota", "metal": r"armadura|metal|casco"}
BACKGROUNDS = {"noche": "#101624", "dia": "#8fc3ea", "atardecer": "#e39a5f", "bosque": "#2d4a2f", "espacio": "#05060c",
               "estudio": "#1d2030", "blanco": "#f2f2f2", "playa": "#f0d9a0", "terror": "#1a0c10"}


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def catalog() -> list[dict]:
    """Personajes preparados (con .glb, miniatura y datos del rig). Si el kit no está, la lista base sin archivos."""
    if CATALOG.is_file():
        try:
            return json.loads(CATALOG.read_text(encoding="utf-8"))["personajes"]
        except (ValueError, KeyError):
            pass
    return [dict(k, listo=False) for k in KIT]


def get(char_id: str) -> dict | None:
    return next((c for c in catalog() if c["id"] == char_id), None)


def choose_base(text: str, items: list[dict] | None = None) -> tuple[dict, int]:
    """Base más parecida a la descripción: suma etiquetas y estilo que aparecen en la frase."""
    t = norm(text)
    words = set(re.findall(r"[a-z0-9]+", t))
    style = next((s for s in STYLES if s in t), None)
    if "dibujo" in t or "infantil" in t:
        style = style or "cartoon"
    if "low poly" in t or "lowpoly" in t:
        style = "lowpoly"
    if "voxel" in t or "minecraft" in t:
        style = "blocky"
    best, best_score = None, -1
    pool = [c for c in (items or catalog()) if c.get("listo", True)] or (items or catalog())
    for c in pool:
        tags = set(c["etiquetas"]) | set(norm(c["nombre"]).split())
        score = 3 * len(words & tags) + sum(1 for w in words if len(w) > 4 and any(tag.startswith(w[:5]) for tag in tags))
        if style and c["estilo"] == style:
            score += 4
        if "mujer" in words | {"chica", "senora"} & words and "mujer" in tags:
            score += 2
        if score > best_score:
            best, best_score = c, score
    return best, best_score


def pick_pose(text: str, actions: list[str]) -> str:
    t = norm(text)
    lower = {a.lower(): a for a in actions}
    for pattern, names in POSES:
        if re.search(pattern, t):
            for n in names:
                if n.lower() in lower:
                    return lower[n.lower()]
            hit = next((a for a in actions if any(n.lower().split("_")[0] in a.lower() for n in names)), None)
            if hit:
                return hit
    return next((a for a in actions if a.lower().startswith("idle")), actions[0] if actions else "")


def variation(text: str, base: dict, seed: int | None = None) -> dict:
    """Parámetros de render sacados de la frase. Lo que no se dice, se deja como en el original."""
    t = norm(text)
    rnd = random.Random(seed)
    colors = {}
    for part, pattern in PARTS.items():
        m = re.search(r"(?:" + pattern + r")\s+(?:de\s+color\s+|color\s+)?([a-z]+)", t)
        if m and m.group(1) in COLORS:
            colors[part] = COLORS[m.group(1)]
    loose = [COLORS[w] for w in re.findall(r"[a-z]+", t) if w in COLORS]
    if loose and not colors:
        colors["ropa"] = loose[0]
    p = {"animacion": pick_pose(text, base.get("animaciones") or []), "fase": 0.35, "colores": colors,
         "matiz": 0.0, "saturacion": 1.0, "cabeza": 1.0, "ancho": 1.0, "alto": 1.0, "angulo": "tres_cuartos",
         "fondo": BACKGROUNDS["estudio"], "suelo": True, "transparente": False, "ancho_px": 360, "alto_px": 640, "muestras": 16}
    if loose and base.get("texturas") and not any(colors.get(k) for k in ("piel", "pelo")):
        p["matiz"] = round(rnd.uniform(-0.5, 0.5), 2) if re.search(r"distint|diferente|otro color|variante", t) else 0.0
    if re.search(r"distint|diferente|variante|aleatori|original", t) and not colors:
        p["matiz"] = round(rnd.uniform(-0.45, 0.45), 2)
    if re.search(r"cabezon|cabeza grande|chibi", t):
        p["cabeza"] = 1.35
    if re.search(r"gordo|gorda|ancho|fornid|robust", t):
        p["ancho"] = 1.25
    if re.search(r"delgad|flac", t):
        p["ancho"] = 0.85
    if re.search(r"alto\b|alta\b|gigante", t):
        p["alto"] = 1.15
    if re.search(r"bajit|pequen|enano|enana", t):
        p["alto"] = 0.85
    for word, angle in (("de frente", "frente"), ("de perfil", "perfil"), ("de espaldas", "espalda")):
        if word in t:
            p["angulo"] = angle
    for word, color in BACKGROUNDS.items():
        if re.search(r"(fondo|en el|en la|de)\s+(de\s+)?" + word, t):
            p["fondo"] = color
    if re.search(r"transparente|sin fondo|recortad", t):
        p.update(transparente=True, suelo=False)
    if re.search(r"horizontal|apaisad|16:9", t):
        p.update(ancho_px=640, alto_px=360)
    if re.search(r"cuadrad", t):
        p.update(ancho_px=480, alto_px=480)
    if re.search(r"alta calidad|mejor calidad|hd\b", t):
        p["muestras"] = 48
    acting(t, base, p)
    return p


GAITS = [(r"coj|renque|herid[oa] en la pierna|lesionad", "cojera"), (r"ancian|viejit|abuel|persona mayor|\bmayor\b", "mayor"),
         (r"sigil|a hurtadillas|de puntillas|agazapad", "sigilo"), (r"cansad|agotad|exhaust", "cansado"),
         (r"triste|deprimid|abatid", "triste"), (r"alegre|feliz|content", "alegre"), (r"enfadad|furios|cabread|enojad", "enfadado")]
WALKING = r"anda|camin|pase|corr|carrera|huy|marcha"


def acting(t: str, base: dict, p: dict) -> None:
    """Actuación: andar con carácter y caídas con peso (los aplica character_acting.py en el nodo)."""
    actions = base.get("animaciones") or []
    falling = re.search(r"se cae|cayendo|caerse|caida|tropez|resbal|desplom|se desmaya", t)
    for pattern, style in GAITS:
        if not re.search(pattern, t) or falling:
            continue
        # cojera, vejez y sigilo ya son una forma de andar; las emociones solo cambian el andar si se pide andar
        if style in ("cojera", "mayor", "sigilo") or re.search(WALKING, t):
            corre = re.search(r"corr|carrera|huy", t) and style != "mayor"
            walk = pick_pose("corre" if corre else "anda", actions)
            if re.search(r"walk|run|jog", walk.lower()):
                p.update(estilo=style, animacion=walk, angulo="perfil" if p["angulo"] == "tres_cuartos" else p["angulo"])
            break
    if falling:
        animal = base.get("estilo") == "animal"
        side = "atras" if re.search(r"resbal|de espaldas|hacia atras", t) else "izquierda" if animal or "de lado" in t else "adelante"
        phase = 0.45 if re.search(r"cayendo|mientras cae|en plena caida", t) else 1.0
        p.update(caida=phase, direccion_caida=side, animacion=pick_pose("quieto", actions), fase=0.2,
                 angulo="perfil" if p["angulo"] == "tres_cuartos" else p["angulo"])


def describe(base: dict, p: dict) -> str:
    bits = [f"pose «{p['animacion']}»" if p.get("animacion") else "pose de reposo"]
    if p.get("estilo"):
        bits.append(f"andar con carácter: {p['estilo']}")
    if "caida" in p:
        bits.append(f"cayéndose hacia {p.get('direccion_caida', 'adelante')}" + (" (en el suelo)" if p["caida"] >= 0.7 else " (en plena caída)"))
    if p.get("colores"):
        bits.append("colores " + ", ".join(f"{k} {v}" for k, v in p["colores"].items()))
    if p.get("matiz"):
        bits.append("otra gama de color")
    for k, label in (("cabeza", "cabeza"), ("ancho", "cuerpo"), ("alto", "altura")):
        if p.get(k, 1.0) != 1.0:
            bits.append(f"{label} x{p[k]}")
    return (f"Crear SOLO un personaje 3D a partir de «{base['nombre']}» ({base['estilo']}, CC0): " + "; ".join(bits) +
            f". Render fijo {p['ancho_px']}x{p['alto_px']} en Cycles CPU (~15-40 s). Sin short ni vídeo.")


GUIDE_FILE = Path(__file__).resolve().parent / "PERSONAJES_3D.md"


def guide() -> str:
    return GUIDE_FILE.read_text(encoding="utf-8") if GUIDE_FILE.is_file() else ""
