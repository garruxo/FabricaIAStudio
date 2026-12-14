"""Funciones puras reutilizables y fáciles de probar."""
import json
from typing import Any


def format_timestamp(seconds: float) -> str:
    total_ms = max(0, round(float(seconds) * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def parse_script(raw: str) -> dict:
    """Guion del short. Acepta el formato por escenas (titulo, subtitulo, personaje, escenas[{texto,
    etiqueta, busqueda}], cta, busqueda_video) y el antiguo (titulo, locucion, busqueda_video)."""
    data: Any = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("El guion debe ser un objeto JSON")
    clean = lambda v, n: " ".join(str(v).split())[:n] if isinstance(v, (str, int, float)) else ""
    escenas = []
    for item in data.get("escenas") or []:
        if isinstance(item, dict) and clean(item.get("texto"), 600):
            escenas.append({"texto": clean(item.get("texto"), 600), "etiqueta": clean(item.get("etiqueta"), 40),
                            "busqueda": clean(item.get("busqueda") or item.get("busqueda_video"), 100)})
    escenas = escenas[:10]
    locucion = " ".join(e["texto"] for e in escenas) or clean(data.get("locucion"), 6000)
    titulo = clean(data.get("titulo"), 120)
    if not titulo or not locucion:
        raise ValueError("El guion necesita titulo y escenas (o locucion).")
    return {"titulo": titulo, "subtitulo": clean(data.get("subtitulo"), 80),
            "personaje": clean(data.get("personaje"), 28) or "Narrador",
            "escenas": escenas, "locucion": locucion, "cta": clean(data.get("cta"), 60),
            "busqueda_video": clean(data.get("busqueda_video"), 100) or (escenas[0]["busqueda"] if escenas else titulo)}