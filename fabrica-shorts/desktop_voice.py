"""Push-to-talk queries using locally installed models and no network fallback."""
import json
import os
from pathlib import Path
import tempfile
from urllib.request import Request

from desktop_peripherals import command


def required_file(variable, *, directory=False):
    value = os.getenv(variable, "").strip()
    path = Path(value)
    if not value or not (path.is_dir() if directory else path.is_file()):
        raise RuntimeError(f"Configura {variable} con la ruta del modelo local.")
    return path


def local_voice(runtime):
    whisper = required_file("GENESIS_VOICE_WHISPER_MODEL", directory=True)
    piper = required_file("GENESIS_VOICE_PIPER_MODEL")
    model = os.getenv("GENESIS_VOICE_OLLAMA_MODEL", "").strip()
    if not model or "cloud" in model.lower():
        raise RuntimeError("Configura GENESIS_VOICE_OLLAMA_MODEL con un modelo de texto instalado en Ollama local.")
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise RuntimeError("Instala faster-whisper en el entorno Python que ejecuta el escritorio.") from error
    with tempfile.TemporaryDirectory(prefix="genesis-voice-") as work:
        recording = Path(work) / "orden.wav"
        reply = Path(work) / "respuesta.wav"
        command(["arecord", "-q", "-d", "5", "-c", "1", "-r", "16000", "-f", "S16_LE", str(recording)])
        speech = WhisperModel(str(whisper), device="cpu", compute_type="int8", local_files_only=True)
        words, _ = speech.transcribe(str(recording), language="es")
        transcript = " ".join(segment.text.strip() for segment in words).strip()
        if not transcript:
            raise RuntimeError("No se reconoció ninguna frase.")
        query = Request("http://127.0.0.1:11434/api/generate", headers={"Content-Type": "application/json"},
            data=json.dumps({"model": model, "stream": False, "format": "json",
                             "options": {"num_predict": 40},
                             "prompt": 'Clasifica la consulta. Devuelve {"consulta":"cola"} si pregunta por la cola '
                                       'de trabajos. Para cualquier otra petición devuelve {"consulta":"otra"}. '
                                       'Consulta del usuario: ' + transcript}).encode())
        try:
            with runtime.opener.open(query, timeout=45) as response:
                intent = json.loads(json.loads(response.read(65536))["response"]).get("consulta")
        except (OSError, ValueError, KeyError) as error:
            raise RuntimeError("No se pudo consultar Ollama local para interpretar la frase.") from error
        if intent == "cola":
            state = runtime.api("/api/production/queue")
            answer = f"Hay {state['queued_count']} trabajos en cola."
            if state["paused"]:
                answer += " La cola está pausada."
        else:
            answer = "Por voz puedo consultar la cola. Usa MASTER para confirmar acciones de producción."
        command(["piper", "--model", str(piper), "--output_file", str(reply)], stdin=answer + "\n")
        command(["aplay", "-q", str(reply)])
        return transcript, answer
