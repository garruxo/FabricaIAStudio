"""Plantilla gráfica de Short vertical (1080x1920, 30 fps, AAC estéreo 48 kHz) montada solo con FFmpeg.

Composición por escenas, al estilo de las guías de vídeo:
- cabecera fija: titular grande y subtítulo en amarillo;
- tarjeta central: número de escena, nombre del personaje, etiqueta animada y bocadillo con su frase;
- botón final (CTA) y firma del canal;
- fondo: el vídeo del nodo de recursos (desenfocado y oscurecido) o, sin vídeo, un fondo de rayos
  generado aquí mismo que gira despacio.

Cada escena dura lo que su texto ocupa en la locución (reparto proporcional al número de caracteres).
"""
from __future__ import annotations

import textwrap
from pathlib import Path

W, H, FPS = 1080, 1920, 30


def fit(w: int = W, h: int = H, fps: int = FPS) -> str:
    """Iguala cualquier vídeo de entrada (resolución, orientación, fps, proporción de píxel, 8/10 bits)
    al formato de salida, para que FFmpeg pueda unir clips de origen distinto sin fallar."""
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,"
            f"fps={fps},format=yuv420p")


def usable_clips(videos: list) -> list:
    """Solo los clips que FFmpeg puede leer y que tienen imagen; los rotos o sin vídeo se descartan."""
    import subprocess
    good = []
    for v in videos:
        try:
            probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height", "-of", "csv=p=0", str(v)],
                                   capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        dims = probe.stdout.strip().split(",")
        if probe.returncode == 0 and len(dims) >= 2 and all(d.strip().isdigit() and int(d) > 0 for d in dims[:2]):
            good.append(v)
    return good
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/noto/NotoSans-Bold.ttf",
)
STICKER_COLORS = ("0xff3d8b", "0xffd23f", "0x22e07a", "0xff8a2f", "0x3dd6ff", "0xb06bff")
BADGE_COLORS = ("0x22e07a", "0xff3d8b", "0xffd23f", "0xff8a2f", "0x3dd6ff", "0xb06bff")
POP = 0.35   # segundos de la animación de entrada


def _font() -> str:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return f"fontfile='{path}'"
    return "font='Sans:style=Bold'"


def _text_file(work: Path, name: str, text: str, width: int) -> str:
    """Texto envuelto en líneas, en un archivo: evita problemas de escape en el filtro."""
    lines = textwrap.wrap(" ".join(str(text).split()), width=width) or [" "]
    path = work / f"{name}.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def scene_times(scenes: list[dict], duration: float) -> list[tuple[float, float]]:
    weights = [max(1, len(s.get("texto", ""))) for s in scenes]
    total, cursor, out = sum(weights), 0.0, []
    for weight in weights:
        span = duration * weight / total
        out.append((round(cursor, 3), round(min(duration, cursor + span), 3)))
        cursor += span
    return out


def build_filter(spec: dict, duration: float, work: Path, videos: list) -> str:
    font = _font()
    scenes = [s for s in spec.get("escenas", []) if str(s.get("texto", "")).strip()] or \
             [{"texto": spec.get("locucion", " "), "etiqueta": ""}]
    times = scene_times(scenes, duration)
    personaje = str(spec.get("personaje") or "Narrador")[:28]
    chains = []
    if videos:
        # Un clip por tramo; si hay tantos clips como escenas, cada uno dura lo que su escena.
        spans = times if len(videos) == len(scenes) else \
            [(duration * i / len(videos), duration * (i + 1) / len(videos)) for i in range(len(videos))]
        for i, (start, end) in enumerate(spans):
            chains.append(f"[{i}:v]{fit()},"
                          f"boxblur=6:1,eq=brightness=-0.16:saturation=1.25,"
                          f"trim=duration={max(0.1, end - start):.3f},setpts=PTS-STARTPTS[c{i}]")
        chains.append("".join(f"[c{i}]" for i in range(len(spans))) +
                      f"concat=n={len(spans)}:v=1:a=0,format=yuv420p,trim=duration={duration:.2f}[bg]")
    else:
        # Rayos de color generados una sola vez y desplazados despacio (barato: solo un recorte por fotograma).
        ray = "gt(sin(14*atan2(Y-1100\\,X-650))\\,0)"
        chains.append(f"color=c=0x15102e:s=1300x2200:d=0.04:r={FPS},format=rgb24,"
                      f"geq=r='22+20*{ray}':g='16+12*{ray}':b='46+40*{ray}',vignette=PI/4,"
                      f"loop=loop=-1:size=1,setpts=N/{FPS}/TB,"
                      f"crop={W}:{H}:x='110+100*sin(t*0.35)':y='140+120*cos(t*0.27)',format=yuv420p,"
                      f"trim=duration={duration:.2f}[bg]")
    draws = [
        # Bandas superior e inferior más oscuras, como en las guías.
        f"drawbox=x=0:y=0:w={W}:h=560:color=0x0b0a1e@0.82:t=fill",
        f"drawbox=x=0:y=1360:w={W}:h=560:color=0x0b0a1e@0.82:t=fill",
        f"drawbox=x=0:y=620:w={W}:h=700:color=0x1a1640@0.78:t=fill",
        f"drawtext={font}:textfile='{_text_file(work, 'titulo', str(spec.get('titulo', '')).upper(), 20)}':"
        "fontsize=70:fontcolor=white:line_spacing=14:x=(w-text_w)/2:y=150:shadowcolor=black@0.6:shadowx=3:shadowy=3",
        f"drawtext={font}:textfile='{_text_file(work, 'subtitulo', spec.get('subtitulo', ''), 34)}':"
        "fontsize=42:fontcolor=0xffd23f:x=(w-text_w)/2:y=420",
        f"drawtext={font}:textfile='{_text_file(work, 'cta', str(spec.get('cta') or 'Sigue el canal para más').upper(), 28)}':"
        "fontsize=46:fontcolor=white:box=1:boxcolor=0xff3d8b:boxborderw=26:x=(w-text_w)/2:"
        f"y=1520+20*max(0\\,1-t/{POP}):alpha='min(1\\,t/{POP})'",
        f"drawtext={font}:textfile='{_text_file(work, 'canal', spec.get('canal') or 'GÉNESIS · Fábrica IA', 40)}':"
        "fontsize=34:fontcolor=white@0.85:x=(w-text_w)/2:y=1660",
    ]
    for index, (scene, (start, end)) in enumerate(zip(scenes, times)):
        on = f"enable='between(t\\,{start}\\,{end})'"
        since = f"(t-{start})"
        fade = f"alpha='min(1\\,max(0\\,{since}/{POP}))'"
        badge = BADGE_COLORS[index % len(BADGE_COLORS)]
        draws.append(f"drawtext={font}:text='{index + 1}':fontsize=46:fontcolor=0x0b0a1e:box=1:boxcolor={badge}:"
                     f"boxborderw=16:x=70:y=665:{on}")
        draws.append(f"drawtext={font}:textfile='{_text_file(work, f'pers{index}', personaje.upper(), 30)}':"
                     f"fontsize=44:fontcolor=white:x=160:y=672:{on}")
        label = str(scene.get("etiqueta", "")).strip()
        if label:
            color = STICKER_COLORS[index % len(STICKER_COLORS)]
            draws.append(f"drawtext={font}:textfile='{_text_file(work, f'etq{index}', label.upper(), 26)}':"
                         f"fontsize=48:fontcolor=0x0b0a1e:box=1:boxcolor={color}:boxborderw=20:"
                         f"x=(w-text_w)/2:y=820-40*max(0\\,1-{since}/{POP}):{fade}:{on}")
        draws.append(f"drawtext={font}:textfile='{_text_file(work, f'dlg{index}', personaje + ': ' + scene['texto'], 36)}':"
                     f"fontsize=40:fontcolor=white:line_spacing=10:box=1:boxcolor=0x0b0a1e@0.88:boxborderw=24:"
                     f"x=(w-text_w)/2:y=990+30*max(0\\,1-{since}/{POP}):{fade}:{on}")
    chains.append("[bg]" + ",".join(draws) + ",format=yuv420p,split=2[v][p]")
    chains.append("[p]fps=1,scale=270:-2[pv]")
    return ";".join(chains)


def command(spec: dict, videos: list[Path], audio: Path, output: Path, preview: Path, duration: float,
            work: Path, extra: list[str]) -> list[str]:
    inputs = [arg for v in videos for arg in ("-stream_loop", "-1", "-i", str(v))]
    audio_index = len(videos)
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y",
            *inputs, "-i", str(audio),
            "-filter_complex", build_filter(spec, duration, work, videos),
            "-map", "[v]", "-map", f"{audio_index}:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", *extra,
            "-t", f"{duration:.2f}", "-movflags", "+faststart", str(output),
            "-map", "[pv]", "-update", "1", "-q:v", "6", "-t", f"{duration:.2f}", str(preview)]
