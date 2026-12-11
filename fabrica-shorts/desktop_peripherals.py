"""Explicit local actions for CUPS and camera capture in Kali."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from flashforge_profile import check_selection, prepare_profile


def command(args, timeout=15, *, stdin=None):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, input=stdin,
                                check=True, env={**os.environ, "LC_ALL": "C"})
        return result.stdout.strip()
    except FileNotFoundError as error:
        raise RuntimeError(f"No se encontró {args[0]} en Kali.") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"{args[0]} no respondió a tiempo.") from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(error.stderr.strip() or f"Falló {args[0]}.") from error


def printers():
    return [line.split()[1] for line in command(["lpstat", "-p"]).splitlines()
            if line.startswith("printer ") and len(line.split()) >= 2]


def print_pdf(queue, document):
    if queue not in printers():
        raise ValueError("La cola de impresión ya no está disponible.")
    path = Path(document).resolve(strict=True)
    with path.open("rb") as source:
        if source.read(5) != b"%PDF-":
            raise ValueError("Selecciona un documento PDF válido.")
    result = command(["lp", "-d", queue, "--", str(path)])
    match = re.search(r"request id is (\S+)", result)
    if not match:
        raise RuntimeError("CUPS no devolvió un identificador de trabajo: " + result)
    return match.group(1)


def print_status(job):
    for option, status in (("not-completed", "Activo en CUPS"), ("completed", "Finalizado en CUPS")):
        rows = command(["lpstat", "-W", option, "-o"]).splitlines()
        for row in rows:
            if row.split() and row.split()[0] == job:
                return f"{status} · {row}"
    return "CUPS ya no enumera el trabajo."


def capture_reference(device="/dev/video0"):
    path = Path(device)
    if not path.is_char_device():
        raise RuntimeError(f"No se detectó una cámara en {device}.")
    with tempfile.NamedTemporaryFile(prefix="genesis-camera-", suffix=".png", delete=False) as target:
        result = Path(target.name)
    try:
        command(["ffmpeg", "-nostdin", "-v", "error", "-f", "v4l2", "-i", str(path),
                 "-frames:v", "1", "-threads", "1", "-y", str(result)])
        if not result.stat().st_size:
            raise RuntimeError("La cámara no devolvió una imagen.")
        return result
    except Exception:
        result.unlink(missing_ok=True)
        raise


def make_stand(destination, nozzle="0.4", material="PLA", *, render_preview=False):
    check_selection(nozzle, material)
    directory = Path(destination).resolve(strict=True)
    extensions = ("blend", "stl", "json", "png") if render_preview else ("blend", "stl", "json")
    if any((directory / f"soporte.{extension}").exists() for extension in extensions):
        raise RuntimeError("La carpeta ya contiene un soporte. Elige otra carpeta.")
    script = Path(__file__).with_name("desktop_stand_blender.py")
    with tempfile.TemporaryDirectory(prefix="genesis-stand-", dir=directory) as staging:
        command(["blender", "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                 "--python", str(script), "--", staging], timeout=120)
        files = [Path(staging) / "soporte.blend", Path(staging) / "soporte.stl"]
        if not all(path.is_file() and path.stat().st_size > 0 for path in files):
            raise RuntimeError("Blender no generó el archivo editable y el STL.")
        profile = prepare_profile(files[1], nozzle, material)
        if render_preview:
            preview = Path(staging) / "soporte.png"
            renderer = Path(__file__).with_name("desktop_stand_preview.py")
            command(["blender", "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code",
                     "1", str(files[0]), "--python", str(renderer), "--", str(preview)], timeout=120)
            if not preview.is_file() or preview.stat().st_size == 0:
                raise RuntimeError("Blender no produjo la vista previa.")
            files.append(preview)
        metadata = Path(staging) / "soporte.json"
        metadata.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        published = []
        try:
            for path in (*files, metadata):
                target = directory / path.name
                os.link(path, target)
                published.append(target)
        except OSError:
            for target in published:
                target.unlink(missing_ok=True)
            raise
    return directory
