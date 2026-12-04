"""Funciones puras reutilizables y fáciles de probar."""
import json
from typing import Any


def format_timestamp(seconds: float) -> str:
    total_ms = max(0, round(float(seconds) * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def parse_script(raw: str) -> dict[str, str]:
    data: Any = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("El guion debe ser un objeto JSON")
    required = ("titulo", "locucion", "busqueda_video")
    cleaned: dict[str, str] = {}
    for key in required:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Campo obligatorio inválido: {key}")
        cleaned[key] = value.strip()
    cleaned["titulo"] = cleaned["titulo"][:120]
    cleaned["locucion"] = cleaned["locucion"][:6000]
    cleaned["busqueda_video"] = cleaned["busqueda_video"][:100]
    return cleaned
