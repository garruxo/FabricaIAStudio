"""Prepare local project references with FFmpeg using bounded output settings."""
import os
from pathlib import Path
import tempfile

from desktop_peripherals import command

FORMATS = {
    ".png": ("png_pipe", "png"),
    ".jpg": ("jpeg_pipe", "png"),
    ".jpeg": ("jpeg_pipe", "png"),
    ".webp": ("webp_pipe", "png"),
    ".mp4": ("mov", "mp4"),
    ".mov": ("mov", "mp4"),
    ".webm": ("matroska", "mp4"),
    ".wav": ("wav", "wav"),
    ".mp3": ("mp3", "wav"),
    ".m4a": ("mov", "wav"),
}


def prepare_reference(source, destination):
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    expected = FORMATS.get(source.suffix.lower())
    if not expected or destination.suffix.lower() != "." + expected[1]:
        raise ValueError("El archivo o el formato de salida no es compatible.")
    demuxer, extension = expected
    args = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-threads", "2", "-f", demuxer, "-i", str(source), "-map_metadata", "-1"]
    scale = "scale='min(iw,1920)':'min(ih,1920)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    if extension == "png":
        args += ["-frames:v", "1", "-vf", scale, "-threads", "2"]
    elif extension == "mp4":
        args += ["-map", "0:v:0", "-map", "0:a:0?", "-filter_threads", "2",
                 "-vf", scale + ",fps=fps='min(source_fps,30)'",
                 "-c:v", "libx264", "-threads:v", "2", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    else:
        args += ["-vn", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
    with tempfile.TemporaryDirectory(prefix="genesis-media-", dir=destination.parent) as temp:
        output = Path(temp) / ("reference." + extension)
        command([*args, str(output)], timeout=180)
        if not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError("FFmpeg no produjo un archivo.")
        os.link(output, destination)
    return destination
