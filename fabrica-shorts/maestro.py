"""API HTTP de la centralita MASTER STUDIO AI."""
import os
import re
import secrets
import uuid
import json
import subprocess
import time
import tempfile
import hashlib
import ipaddress
import requests
from fastapi import BackgroundTasks
from pathlib import Path
from typing import Annotated

from celery import chain
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from worker import app as celery_app, generar_guion, generar_audio_y_subs, renderizar_short, _find_video_url, PEXELS_MAX_DOWNLOAD_MB, TTS_VOICE
import autolink
import master_link
import synapse
import stock_media
import sentinel
import telemetry
import cluster
from cluster import router as cluster_router, WorkTaskSubmission, TaskSubmission
from intelligence import router as intelligence_router
from studio_fabrication import router as fabrication_router
import media_library

BASE_DIR = Path(__file__).resolve().parent
SALIDA_DIR = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
SALIDA_DIR.mkdir(parents=True, exist_ok=True)
MASTER_API_TOKEN = os.getenv("MASTER_API_TOKEN", "").strip()

# Bootstrap seguro: si no se ha definido un secreto real, la centralita crea
# uno persistente en el volumen de salida. No se imprime en los registros.
if not MASTER_API_TOKEN or MASTER_API_TOKEN.upper().startswith("CAMBIA"):
    master_token_file = SALIDA_DIR / ".master_admin_token"
    if not master_token_file.exists():
        # Both listeners share this volume. Publish only a complete token, and
        # let the first listener that creates the final path win.
        with tempfile.NamedTemporaryFile(mode="w", dir=SALIDA_DIR, encoding="utf-8") as candidate:
            candidate.write(secrets.token_urlsafe(48) + "\n")
            candidate.flush()
            try:
                os.link(candidate.name, master_token_file)
            except FileExistsError:
                pass
    MASTER_API_TOKEN = master_token_file.read_text(encoding="utf-8").strip()
    if not MASTER_API_TOKEN:
        raise RuntimeError("El archivo .master_admin_token está vacío.")
    os.environ["MASTER_API_TOKEN"] = MASTER_API_TOKEN
# cluster.py se importa antes de este bootstrap; sincronizamos el secreto.
cluster.TOKEN = MASTER_API_TOKEN

app = FastAPI(
    title="MASTER STUDIO AI",
    version="1.1.0",
    description="Centralita local para coordinar departamentos y trabajadores de IA.",
)
@app.on_event("startup")
def _resume_interrupted_workflows():
    """Las producciones se orquestan dentro de este proceso. Si el máster se reinicia, las que estaban
    en marcha se reanudan desde la fase en que iban, reutilizando las tareas ya creadas en los nodos."""
    import threading
    try:
        with cluster.connect() as db:
            rows = db.execute("SELECT id,topic,require_review FROM shorts_workflows WHERE status IN ('QUEUED','RUNNING')").fetchall()
    except Exception:
        return
    for row in rows:
        threading.Thread(target=run_distributed_short, args=(row["id"], row["topic"]),
                         kwargs={"require_master_review": bool(row["require_review"])}, daemon=True,
                         name="short-" + row["id"][:8]).start()


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.middleware("http")
async def studio_no_stale_cache(request: Request, call_next):
    """El panel (y el programa de escritorio, que usa WebKit) debe revalidar siempre su HTML/JS/CSS:
    sin esto se quedaba con versiones viejas en caché tras cada actualización."""
    response = await call_next(request)
    if request.url.path == "/studio" or request.url.path.startswith("/static/studio"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response
app.include_router(cluster_router)
app.include_router(intelligence_router)
app.include_router(fabrication_router)
app.include_router(media_library.router)
import agent_commands
app.include_router(agent_commands.router)
import node_specialties
app.include_router(node_specialties.router)
node_specialties.start_auto()
import studio_render
app.include_router(studio_render.router)
import external_ai
app.include_router(external_ai.router)
import resource_hub
app.include_router(resource_hub.router)
app.include_router(resource_hub.node_router)
import marketing
app.include_router(marketing.router)
app.include_router(marketing.public_router)


class ShortRequest(BaseModel):
    tema: Annotated[str, Field(min_length=3, max_length=500)]
    ai_provider: str = Field(default="local", pattern="^(local|cloud)$")
    ai_model: str = Field(default="", max_length=120)
    require_master_review: bool = True
    personaje: str = Field(default="", pattern=r"^@?[a-z0-9]{0,30}$")    # narrador de la biblioteca
    voz: str = Field(default="", pattern=r"^([a-z]{2,3}-[A-Za-z0-9-]+Neural)?$")
    idioma: str = Field(default="", pattern=r"^([a-z]{2})?$")


class DeviceTokenRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    ip_address: str = Field(min_length=3, max_length=64)
    role: str = Field(default="worker", pattern="^(master|worker)$")


class InstallModelsRequest(BaseModel):
    models: list[str] = Field(min_length=1, max_length=10)


class OllamaSetupRequest(BaseModel):
    action: str = Field(pattern="^(install_ollama|start_ollama)$")


class QueueControlRequest(BaseModel):
    paused: bool


class SelectModelRequest(BaseModel):
    model: str = Field(min_length=3, max_length=80)


def require_master_token(request: Request, authorization: str | None = Header(default=None)):
    """Acepta el token maestro o un token individual emitido para un dispositivo."""
    if getattr(request.state, "autolink_master", False):
        return True
    if not MASTER_API_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Centralita sin configurar: define MASTER_API_TOKEN en el archivo .env y reinicia.",
        )
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if supplied and secrets.compare_digest(supplied, MASTER_API_TOKEN):
        return True
    if supplied and cluster.device_token_valid(supplied, request.client.host if request.client else None, required_role="master"):
        return True
    raise HTTPException(status_code=401, detail="Token no válido, ausente o revocado.")


def require_admin_token(request: Request, authorization: str | None = Header(default=None)):
    """Solo el token maestro puede crear, consultar o revocar credenciales."""
    if getattr(request.state, "autolink_master", False):
        if sentinel.enabled():
            raise HTTPException(403, "Utiliza la consola de Kali para administrar credenciales.")
        return True
    if not MASTER_API_TOKEN:
        raise HTTPException(status_code=503, detail="Configura MASTER_API_TOKEN en el servidor.")
    expected = f"Bearer {MASTER_API_TOKEN}"
    if authorization and secrets.compare_digest(authorization, expected):
        return True
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if not sentinel.enabled() and supplied and cluster.device_token_valid(supplied, request.client.host if request.client else None, required_role="master"):
        return True
    raise HTTPException(status_code=403, detail="Esta operación requiere un dispositivo con rol MASTER.")



def require_kali_operator(authorization: str | None = Header(default=None)):
    if not authorization or not secrets.compare_digest(authorization, f"Bearer {MASTER_API_TOKEN}"):
        raise HTTPException(403, "Inicia sesión con el token de la centralita en Kali.")


app.add_api_route("/api/autolink/master/requests", master_link.pending, methods=["GET"],
                  dependencies=[Depends(require_kali_operator)])
app.add_api_route("/api/autolink/master/requests/{device_id}/approve", master_link.approve, methods=["POST"],
                  dependencies=[Depends(require_kali_operator)])


app.add_api_route("/api/autolink/requests", autolink.pending_nodes, methods=["GET"],
                  dependencies=[Depends(require_admin_token)])
app.add_api_route("/api/autolink/requests/{node_id}/approve", autolink.approve_node, methods=["POST"],
                  dependencies=[Depends(require_admin_token)])
app.add_api_route("/api/autolink/nodes/{node_id}", autolink.revoke_node, methods=["DELETE"],
                  dependencies=[Depends(require_admin_token)])


# Independent, expiring invitations for locally hosted NODE installers.
from fastapi.responses import HTMLResponse
from html import escape
from contextlib import closing

class JoinInvitation(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expires_minutes: int = Field(default=60, ge=5, le=1440)

def _join_db():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS join_invitations (
        digest TEXT PRIMARY KEY, name TEXT NOT NULL, expires REAL NOT NULL,
        accepted REAL, revoked REAL)""")
    db.commit()
    return db

def _join_lookup(code):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise HTTPException(404, "Invitación no disponible")
    digest = hashlib.sha256(code.encode()).hexdigest()
    with closing(_join_db()) as db, db:
        row = db.execute("SELECT * FROM join_invitations WHERE digest=? AND expires>? AND revoked IS NULL AND accepted IS NULL",
                         (digest, time.time())).fetchone()
    if not row:
        raise HTTPException(404, "Invitación no disponible")
    return digest, row

@app.post("/api/deployment/invitations", status_code=201, dependencies=[Depends(require_admin_token)])
def create_join_invitation(body: JoinInvitation):
    code = secrets.token_urlsafe(32)
    digest = hashlib.sha256(code.encode()).hexdigest()
    expires = time.time() + body.expires_minutes * 60
    with closing(_join_db()) as db, db:
        db.execute("INSERT INTO join_invitations(digest,name,expires) VALUES(?,?,?)",
                   (digest, body.name, expires))
    return {"path": "/unirse/" + code, "expires": expires, "id": digest,
            "portal_origin": os.getenv("GENESIS_PORTAL_ORIGIN", "https://192.168.18.19:8443").rstrip("/")}

@app.delete("/api/deployment/invitations/{invitation_id}", dependencies=[Depends(require_admin_token)])
def revoke_join_invitation(invitation_id: str):
    if not re.fullmatch(r"[a-f0-9]{64}", invitation_id):
        raise HTTPException(404, "Invitación no disponible")
    with closing(_join_db()) as db, db:
        db.execute("UPDATE join_invitations SET revoked=? WHERE digest=?", (time.time(), invitation_id))
    return {"ok": True}

_JOIN_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                 "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}

@app.get("/unirse/{code}", response_class=HTMLResponse, include_in_schema=False)
def join_page(code: str, request: Request):
    if request.scope.get("scheme") != "https":
        raise HTTPException(403, "El portal requiere HTTPS")
    _, row = _join_lookup(code)
    name = escape(row["name"])
    available = (SALIDA_DIR / "installers" / "genesis-node.apk").is_file()
    action = ('<form method="post"><button>Aceptar y descargar GENESIS NODE</button></form>'
              if available else '<p>El instalador aún no está disponible. Contacta con el administrador.</p>')
    return HTMLResponse(f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GENESIS · Incorporación</title><style>
body{{background:#0a1120;color:#e1efff;font:17px system-ui;margin:0;padding:24px}}
main{{max-width:480px;margin:8vh auto;background:#142239;padding:28px;border-radius:20px}}
h1{{color:#81d8ff;letter-spacing:5px}}button{{background:#1764a0;color:white;border:0;border-radius:12px;padding:16px;width:100%;font:inherit}}
</style><main><h1>GENESIS</h1><h2>Invitación de colaboración</h2>
<p>Dispositivo invitado: {name}</p><p>Descarga el instalador Android alojado en esta centralita.
La instalación requiere tu confirmación. Descargar no concede acceso a la fábrica.</p>
{action}<p>Si no deseas colaborar, cierra esta página.</p></main></html>""", headers=_JOIN_HEADERS)

@app.post("/unirse/{code}", include_in_schema=False)
def download_join_installer(code: str, request: Request):
    if request.scope.get("scheme") != "https":
        raise HTTPException(403, "El portal requiere HTTPS")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Solicitud externa no permitida")
    digest, _ = _join_lookup(code)
    root = SALIDA_DIR / "installers"
    target = root / "genesis-node.apk"
    if root.is_symlink() or target.is_symlink() or not target.is_file():
        raise HTTPException(503, "Instalador NODE no disponible")
    expected = os.getenv("GENESIS_NODE_SHA256", "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise HTTPException(503, "Instalador no aprobado por el administrador")
    with target.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if not secrets.compare_digest(expected, actual):
        raise HTTPException(503, "Integridad del instalador no válida")
    with closing(_join_db()) as db, db:
        result = db.execute("UPDATE join_invitations SET accepted=? WHERE digest=? AND expires>? AND revoked IS NULL AND accepted IS NULL",
                            (time.time(), digest, time.time()))
        if not result.rowcount:
            raise HTTPException(404, "Invitación no disponible")
    return FileResponse(target, filename="genesis-node.apk",
                        media_type="application/vnd.android.package-archive", headers=_JOIN_HEADERS)


class ImpactRequest(BaseModel):
    engine: str = Field(default="ollama", pattern="^ollama$")
    topic: str = Field(min_length=3, max_length=1000)
    platform: str = Field(pattern="^(YouTube|TikTok|Instagram|Facebook)$")
    agent: str = Field(pattern="^(titles|description|hashtags|strategy)$")


@app.post("/api/impact/generate", dependencies=[Depends(require_master_token)])
def impact_generate(body: ImpactRequest):
    missions = {
        "titles": "Propón cinco títulos claros y fieles al contenido.",
        "description": "Redacta una descripción breve y otra ampliada.",
        "hashtags": "Propón hasta diez hashtags relevantes, sin afirmar que son tendencia.",
        "strategy": "Propón un calendario editorial de siete días, ideas y métricas de evaluación."
    }
    system = "Eres un editor de IMPACT. Responde en español. " + missions[body.agent] + " No inventes estadísticas, tendencias ni hechos. No propongas spam, engaños ni exposición de datos personales. Solo prepara borradores para revisión humana."
    prompt = json.dumps({"plataforma": body.platform, "tema": body.topic}, ensure_ascii=False)
    engine = "ollama"
    result = _impact_engine(engine, system, prompt)
    return {"agent": body.agent, "draft": result, "review_required": True, "source": engine, "requested_engine": body.engine, "live_trends": False}


def _impact_engine(engine, system, prompt):
    if engine != "ollama":
        raise HTTPException(403, "Solo Ollama local.")
    try:
        response = requests.post(
            os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat",
            json={"model": os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b"), "stream": False,
                  "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                  "options": {"num_predict": 650}},
            timeout=(5, 120), allow_redirects=False)
        response.raise_for_status()
        result = response.json()["message"]["content"].strip()
        if not result:
            raise ValueError("empty")
        return result
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Motor editorial Ollama no disponible.")


class ImpactCouncilRequest(ImpactRequest):
    pass


@app.post("/api/impact/council", dependencies=[Depends(require_master_token)])
def impact_council(body: ImpactCouncilRequest):
    return _run_impact_council(body, lambda *args: None)


def _run_impact_council(body, emit):
    emit("ollama", "generating")
    draft = impact_generate(ImpactRequest(topic=body.topic, platform=body.platform, agent=body.agent))["draft"]
    emit("ollama", "proposed", draft)
    return {"proposals": {"ollama": draft}, "votes": {}, "winner": None, "draft": draft, "review_required": True, "status": "local_fallback", "live_trends": False}


# Bounded in-memory live sessions; no provider credentials in events.
import threading
_impact_live_lock = threading.Lock()
_impact_live_jobs = {}


@app.post("/api/impact/council/live", status_code=202, dependencies=[Depends(require_master_token)])
def start_impact_live(body: ImpactCouncilRequest):
    job_id = str(uuid.uuid4())
    with _impact_live_lock:
        for key in list(_impact_live_jobs):
            job = _impact_live_jobs[key]
            if job["status"] != "running" and time.time() - job["updated"] > 3600:
                del _impact_live_jobs[key]
        if any(j["status"] == "running" for j in _impact_live_jobs.values()) or len(_impact_live_jobs) >= 32:
            raise HTTPException(429, "Consejo ocupado o historial temporal lleno.")
        _impact_live_jobs[job_id] = {"status": "running", "events": [], "updated": time.time()}
    def emit(engine, stage, value=None):
        with _impact_live_lock:
            job = _impact_live_jobs[job_id]
            job["events"].append({"engine": engine, "stage": stage, "value": value, "at": time.time()})
            job["updated"] = time.time()
    def run():
        try:
            result = _run_impact_council(body, emit)
            with _impact_live_lock:
                _impact_live_jobs[job_id].update(status="finished", result=result, updated=time.time())
        except Exception:
            with _impact_live_lock:
                _impact_live_jobs[job_id].update(status="failed", updated=time.time())
    threading.Thread(target=run, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/impact/council/live/{job_id}", dependencies=[Depends(require_master_token)])
def get_impact_live(job_id: str):
    with _impact_live_lock:
        job = _impact_live_jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Sesión no disponible.")
        return {**job, "events": list(job["events"])}


@app.get("/api/devices", dependencies=[Depends(require_admin_token)])
def list_device_tokens():
    with cluster.connect() as db:
        rows = db.execute(
            "SELECT id,name,ip_address,role,created_at,last_used,revoked_at FROM device_tokens ORDER BY created_at DESC"
        ).fetchall()
    return {"devices": [dict(row) for row in rows]}


@app.post("/api/devices", status_code=201, dependencies=[Depends(require_admin_token)])
def create_device_token(body: DeviceTokenRequest, request: Request):
    try:
        ip_value = str(ipaddress.ip_address(body.ip_address.strip()))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Introduce una dirección IPv4 o IPv6 válida.") from exc
    device_id = str(uuid.uuid4())
    raw_token = "MSAI_" + secrets.token_urlsafe(36)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = time.time()
    with cluster.connect() as db:
        db.execute(
            "INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role) VALUES(?,?,?,?,?,?)",
            (device_id, body.name.strip(), ip_value, token_hash, now, body.role),
        )
        db.commit()
    return {
        "device_id": device_id,
        "name": body.name.strip(),
        "ip_address": ip_value,
        "role": body.role,
        "token": raw_token,
        "created_at": now,
        "message": "Copia este token ahora: solo se muestra durante la creación.",
    }


@app.delete("/api/devices/{device_id}", dependencies=[Depends(require_admin_token)])
def revoke_device_token(device_id: str):
    with cluster.connect() as db:
        cur = db.execute(
            "UPDATE device_tokens SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
            (time.time(), device_id),
        )
        db.commit()
    if not cur.rowcount:
        raise HTTPException(status_code=404, detail="Dispositivo no encontrado o ya revocado.")
    return {"device_id": device_id, "revoked": True}


@app.get("/api/session", dependencies=[Depends(require_master_token)])
def current_session():
    return {"role": "master", "permissions": ["production:read", "production:write", "nodes:manage", "devices:manage", "ai:manage", "marketing:approve"]}


class LiverpoolDiagnostic(BaseModel):
    node_id: str = Field(pattern=r"^android-[a-f0-9]{32}$")
    kind: str = Field(pattern=r"^(media_probe|video_encode|audio_mix|render_scene)$")


@app.post("/api/liverpool/proposals", status_code=201, dependencies=[Depends(require_master_token)])
def create_liverpool_proposal(body: LiverpoolDiagnostic):
    import liverpool_proposals as mailbox
    with closing(autolink.database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT n.metadata FROM nodes n JOIN autolink a ON a.id=n.id
                            WHERE n.id=? AND a.approved=1""", (body.node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Nodo no autorizado")
        metadata = json.loads(row["metadata"] or "{}")
        if metadata.get("platform") != "Linux" or metadata.get("device_model") != "PS4 Liverpool":
            raise HTTPException(409, "Nodo incompatible")
        identifier = uuid.uuid4().hex
        mailbox.offer(db, body.node_id, identifier, body.kind)
    return {"proposal_id": identifier, "production_enabled": False}


@app.get("/api/liverpool/proposals/{proposal_id}", dependencies=[Depends(require_master_token)])
def read_liverpool_proposal(proposal_id: str):
    import liverpool_proposals as mailbox
    with closing(autolink.database()) as db, db:
        mailbox.schema(db)
        row = db.execute("SELECT * FROM liverpool_proposals WHERE id=?", (proposal_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Propuesta desconocida")
        return {"proposal_id": row["id"], "node_id": row["node"],
                "task": json.loads(row["task"]), "created": row["created"],
                "response": json.loads(row["response"]) if row["response"] else None,
                "production_enabled": False}


@app.get("/api/production/queue", dependencies=[Depends(require_master_token)])
def production_queue_state():
    with cluster.connect() as db:
        row = db.execute("SELECT value FROM system_settings WHERE key='queue_paused'").fetchone()
    return {"paused": bool(row and row["value"] == "true")}


@app.put("/api/production/queue", dependencies=[Depends(require_master_token)])
def control_production_queue(body: QueueControlRequest):
    with cluster.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not body.paused and db.execute("SELECT 1 FROM evolution_holds WHERE device='*'").fetchone():
            raise HTTPException(409, "Hay mantenimiento de EVOLUTION en curso.")
        db.execute("UPDATE system_settings SET value=?,updated_at=? WHERE key='queue_paused'",
                   ("true" if body.paused else "false", time.time()))
        db.commit()
    return {"paused": body.paused, "message": "Cola pausada." if body.paused else "Cola reanudada."}


@app.post("/api/production/tasks/{task_id}/cancel", dependencies=[Depends(require_master_token)])
def cancel_production_task(task_id: str):
    with cluster.connect() as db:
        row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Tarea no encontrada.")
        if row["status"] != "queued":
            raise HTTPException(409, "Solo se pueden cancelar tareas que todavía están en cola. Una tarea en ejecución no se interrumpe a la fuerza.")
        db.execute("UPDATE tasks SET status='cancelled',updated_at=? WHERE id=?",
                   (time.time(), task_id))
        db.commit()
    return {"task_id": task_id, "status": "cancelled"}


@app.post("/api/production/tasks/{task_id}/retry", dependencies=[Depends(require_master_token)])
def retry_production_task(task_id: str):
    with cluster.connect() as db:
        row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Tarea no encontrada.")
        if row["status"] != "failed":
            raise HTTPException(409, "Solo se pueden reintentar tareas fallidas.")
        db.execute("""UPDATE tasks SET status='queued',assigned_node=NULL,lease_until=NULL,
                      attempts=0,result=NULL,error=NULL,updated_at=? WHERE id=?""",
                   (time.time(), task_id))
        # Si esa tarea tumbó una producción, la producción se reanuda sola desde esa fase.
        wf = db.execute("""SELECT id,topic,require_review FROM shorts_workflows WHERE status='FAILED' AND ? IN
                           (script_task_id,audio_task_id,assets_task_id,render_task_id)""", (task_id,)).fetchone()
        if wf:
            db.execute("UPDATE shorts_workflows SET status='RUNNING',error=NULL,updated_at=? WHERE id=?",
                       (time.time(), wf["id"]))
        db.commit()
    if wf:
        import threading
        threading.Thread(target=run_distributed_short, args=(wf["id"], wf["topic"]),
                         kwargs={"require_master_review": bool(wf["require_review"])}, daemon=True,
                         name="short-" + wf["id"][:8]).start()
    return {"task_id": task_id, "status": "queued", "workflow_resumed": bool(wf)}


@app.get("/api/ai/nodes", dependencies=[Depends(require_master_token)])
def list_node_ai():
    with cluster.connect() as db:
        rows = db.execute("SELECT * FROM nodes ORDER BY name").fetchall()
    result = []
    for row in rows:
        node = cluster._node(row)
        benchmark = (node.get("metadata") or {}).get("benchmark") or {}
        result.append({
            "node_id": node["id"], "name": node["name"], "role": node["role"],
            "status": node["status"], "last_seen": node["last_seen"],
            "ollama_available": benchmark.get("ollama_available", False),
            "ollama_binary": benchmark.get("ollama_binary", False),
            "installed_models": benchmark.get("installed_models", []),
            "selected_model": benchmark.get("selected_model", ""),
            "model_options": benchmark.get("model_options", []),
            "recommended_model": benchmark.get("recommended_model", ""),
            "disk_free_gb": benchmark.get("disk_free_gb", 0),
        })
    return {"nodes": result}


@app.post("/api/ai/nodes/{node_id}/ollama", status_code=202, dependencies=[Depends(require_master_token)])
def setup_node_ollama(node_id: str, body: OllamaSetupRequest):
    with cluster.connect() as db:
        node = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not node:
            raise HTTPException(404, "Nodo desconocido.")
        if time.time() - node["last_seen"] > 90:
            raise HTTPException(409, "El nodo está desconectado.")
        metadata = json.loads(node["metadata"] or "{}")
        benchmark = metadata.get("benchmark") or {}
        if str(benchmark.get("os", "")).lower() in {"android", "termux"}:
            raise HTTPException(422, "Este nodo Android no admite el instalador oficial de Ollama.")
        task_id, now = str(uuid.uuid4()), time.time()
        payload = {"action": body.action, "target_node_id": node_id, "_priority": 1,
                   "title": "Preparar motor Ollama"}
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""",
                   (task_id, "node_setup", json.dumps(payload), now, now))
        db.commit()
    return {"task_id": task_id, "node_id": node_id, "action": body.action, "status": "queued"}


@app.post("/api/ai/nodes/{node_id}/models", status_code=202, dependencies=[Depends(require_master_token)])
def install_node_models(node_id: str, body: InstallModelsRequest):
    selected = list(dict.fromkeys(body.models))
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Nodo desconocido.")
        node = cluster._node(row)
        benchmark = (node.get("metadata") or {}).get("benchmark") or {}
        if time.time() - node["last_seen"] > 90:
            raise HTTPException(409, "El nodo está desconectado.")
        if not benchmark.get("ollama_available"):
            raise HTTPException(409, "Ollama no está instalado o iniciado en este nodo.")
        options = {item.get("name"): item for item in benchmark.get("model_options", [])}
        unsupported = [model for model in selected if model not in options]
        if unsupported:
            raise HTTPException(422, "El hardware no admite: " + ", ".join(unsupported))
        task_id, now = str(uuid.uuid4()), time.time()
        payload = {"action": "install_models", "models": selected, "target_node_id": node_id,
                   "_priority": 1, "title": "Descargar modelos de IA"}
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""",
                   (task_id, "node_setup", json.dumps(payload), now, now))
        db.commit()
    return {"task_id": task_id, "node_id": node_id, "models": selected, "status": "queued"}


@app.post("/api/ai/nodes/{node_id}/select-model", status_code=202, dependencies=[Depends(require_master_token)])
def select_node_model(node_id: str, body: SelectModelRequest):
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Nodo desconocido.")
        node = cluster._node(row)
        benchmark = (node.get("metadata") or {}).get("benchmark") or {}
        if body.model not in benchmark.get("installed_models", []):
            raise HTTPException(422, "El modelo seleccionado no está instalado en ese nodo.")
        task_id, now = str(uuid.uuid4()), time.time()
        payload = {"action": "select_model", "model": body.model, "target_node_id": node_id,
                   "_priority": 1, "title": "Seleccionar modelo IA"}
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""",
                   (task_id, "node_setup", json.dumps(payload), now, now))
        db.commit()
    return {"task_id": task_id, "node_id": node_id, "model": body.model, "status": "queued"}


@app.get("/api/ai/cloud", dependencies=[Depends(require_master_token)])
def get_cloud_ai_config():
    return {"enabled": False, "local_only": True}

@app.put("/api/ai/cloud", dependencies=[Depends(require_master_token)])
@app.post("/api/ai/cloud/test", dependencies=[Depends(require_master_token)])
@app.post("/api/ai/chat", dependencies=[Depends(require_master_token)])
def external_ai_removed():
    raise HTTPException(410, "Integración externa eliminada. Solo IA local.")


@app.get("/", include_in_schema=False)
def panel_principal():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/neural-core", include_in_schema=False)
def neural_core_redirect():
    from fastapi.responses import RedirectResponse
    origin = os.getenv("GENESIS_PORTAL_ORIGIN", "https://192.168.18.19:8443").rstrip("/")
    return RedirectResponse(origin + "/neural")


@app.get("/network", include_in_schema=False)
def network_panel():
    """Panel opcional para visualizar nodos, servidor y fábrica."""
    return FileResponse(BASE_DIR / "static" / "network.html")

@app.get("/node", include_in_schema=False)
def node_application():
    """Interfaz universal para incorporar y perfilar dispositivos trabajadores."""
    return FileResponse(BASE_DIR / "static" / "node.html")


@app.get("/health")
def health():
    return {"estado": "ok", "servicio": "master-studio-ai"}


@app.get("/api/estado", dependencies=[Depends(require_master_token)])
def estado_centralita():
    try:
        with cluster.connect() as db:
            rows = db.execute("SELECT name,last_seen FROM nodes ORDER BY name").fetchall()
        now = time.time()
        connected = [row["name"] for row in rows if now - row["last_seen"] < 90]
        redis_ok = bool(celery_app.backend.client.ping())
        return {
            "centralita": "ONLINE",
            "redis": "ONLINE" if redis_ok else "OFFLINE",
            "nodos_conectados": len(connected),
            "nodos": connected,
            "departamentos": [
                {"id": "shorts", "nombre": "Fábrica Shorts IA", "estado": "DISPONIBLE", "tipo": "produccion"},
                {"id": "cine", "nombre": "Estudio de cine", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "guion", "nombre": "Laboratorio de guiones", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "imagen", "nombre": "Estudio de imagen", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "audio", "nombre": "Estudio de audio", "estado": "PREPARADO", "tipo": "modulo"},
            ],
        }
    except Exception:
        return {
            "centralita": "ONLINE", "redis": "SIN_CONEXION",
            "nodos_conectados": 0, "nodos": [],
            "departamentos": [{"id": "shorts", "nombre": "Fábrica Shorts IA",
                               "estado": "SIN_CONEXION", "tipo": "produccion"}],
        }

@app.post("/crear-short", status_code=202, dependencies=[Depends(require_master_token)])
def lanzar_produccion(request: ShortRequest):
    job_id = str(uuid.uuid4())
    workflow = chain(
        generar_guion.s(job_id, request.tema.strip()),
        generar_audio_y_subs.s(),
        renderizar_short.s(),
    )
    with cluster.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM evolution_holds WHERE device='*'").fetchone():
            raise HTTPException(409, "Hay mantenimiento de EVOLUTION en curso.")
        try:
            result = workflow.apply_async()
        except Exception as exc:
            raise HTTPException(status_code=503, detail="No se pudo enviar el trabajo a la cola.") from exc
    return {"job_id": job_id, "task_id": result.id, "estado": "EN_COLA"}


@app.get("/trabajos/{task_id}", dependencies=[Depends(require_master_token)])
def estado_trabajo(task_id: str):
    if len(task_id) > 100 or not task_id.strip():
        raise HTTPException(status_code=400, detail="Identificador de tarea no válido.")
    result = celery_app.AsyncResult(task_id)
    response = {"task_id": task_id, "estado": result.state}
    if result.successful():
        response["resultado"] = result.result
    elif result.failed():
        response["error"] = "La tarea ha fallado. Consulta los registros del trabajador."
    return response


@app.get("/nodos", dependencies=[Depends(require_master_token)])
def estado_nodos():
    try:
        inspector = celery_app.control.inspect(timeout=2)
        active = inspector.active_queues() or {}
        return {"total_nodos_conectados": len(active), "detalle_nodos": active}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="No se pudo consultar Redis o los trabajadores.") from exc


@app.get("/descargas/{job_id}", dependencies=[Depends(require_master_token)])
def descargar_short(job_id: str):
    if not re.fullmatch(r"[a-f0-9-]{8,36}", job_id):
        raise HTTPException(status_code=400, detail="Identificador no válido.")
    target = (SALIDA_DIR / job_id / "SHORT_FINAL.mp4").resolve()
    if SALIDA_DIR not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="El vídeo todavía no está disponible.")
    return synapse.MeteredFile(target, origin=synapse.CENTRAL, destination="production-client",
                               task_id=job_id, media_type="video/mp4", filename=f"short-{job_id}.mp4")


PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
SCRIPT_MODEL = os.getenv("SCRIPT_MODEL", "qwen2.5:3b").strip()
SHORT_CHANNEL = os.getenv("SHORT_CHANNEL", "GÉNESIS · Fábrica IA").strip()
SCRIPT_INSTRUCTIONS = (
    "Escribe el guion de un YouTube Short vertical de 30 a 40 segundos sobre: {topic}.\n"
    "Devuelve SOLO un objeto JSON válido, sin markdown, con estas claves:\n"
    '- "titulo": titular gancho en mayúsculas, máximo 8 palabras;\n'
    '- "subtitulo": una línea corta de contexto (serie, capítulo o tema);\n'
    '- "personaje": nombre del personaje que narra (inventado, original);\n'
    '- "escenas": lista de 5 a 7 objetos con "texto" (lo que dice el personaje: 1 o 2 frases, 12 a 22 palabras), '
    '"etiqueta" (2 a 5 palabras en mayúsculas que resumen la escena) y "busqueda" (2 o 3 palabras EN INGLÉS '
    "para buscar un vídeo de fondo de esa escena);\n"
    '- "cta": llamada a la acción final de 3 a 6 palabras;\n'
    '- "busqueda_video": 2 o 3 palabras en inglés para el fondo general.\n'
    "En total la locución debe sumar entre 90 y 120 palabras. Español natural, frases claras, sin emojis.")
DISTRIBUTED_TIMEOUT = int(os.getenv("DISTRIBUTED_WORKFLOW_TIMEOUT", "3600"))


def _workflow_update(workflow_id: str, **fields):
    allowed = {"status", "stage", "script_task_id", "audio_task_id",
               "assets_task_id", "render_task_id", "result", "error"}
    values = {k: v for k, v in fields.items() if k in allowed}
    values["updated_at"] = time.time()
    with cluster.connect() as db:
        assignments = ",".join(f"{key}=?" for key in values)
        db.execute(f"UPDATE shorts_workflows SET {assignments} WHERE id=?",
                   (*[json.dumps(v) if k == "result" and v is not None else v
                      for k, v in values.items()], workflow_id))
        db.commit()


def _workflow_task(task_id: str, timeout: int = DISTRIBUTED_TIMEOUT, *, reviewed=False) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with cluster.connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            decision = db.execute("""SELECT m.decision,r.child FROM master_task_reviews m
                                  LEFT JOIN task_revisions r ON r.parent=m.task_id WHERE m.task_id=?""",
                                  (task_id,)).fetchone() if reviewed else None
        if not row:
            raise RuntimeError(f"No existe la tarea distribuida {task_id}")
        if row["status"] == "completed":
            if not reviewed or (decision and decision["decision"] == "approved"):
                return json.loads(row["result"] or "{}")
            if decision and decision["decision"] == "rejected":
                raise RuntimeError(f"MASTER rechazó el resultado de {task_id}.")
            if decision and decision["child"]:
                task_id = decision["child"]
        if row["status"] == "failed":
            raise RuntimeError(row["error"] or f"Falló la tarea {task_id}")
        time.sleep(3)
    raise TimeoutError(f"Tiempo agotado esperando la tarea {task_id}")


def _image_clip(image: Path, target: Path) -> Path | None:
    """Convierte una imagen fija en un clip vertical de 6 s para usarla de fondo."""
    target.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(image), "-t", "6", "-r", "30",
                           "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,format=yuv420p",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", str(target)],
                          capture_output=True, timeout=300)
    return target if done.returncode == 0 and target.is_file() else None


def _store_master_file(path: Path, task_id: str) -> str:
    cluster.FILES.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    target = cluster.FILES / file_id
    synapse.copy_to_production(path, target, task_id, origin=synapse.FACTORY, destination=synapse.CENTRAL)
    hasher = hashlib.sha256()
    with target.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    with cluster.connect() as db:
        db.execute("""INSERT INTO files(id,name,path,size,sha256,created_at,task_id)
                      VALUES(?,?,?,?,?,?,?)""",
                   (file_id, path.name, str(target), target.stat().st_size,
                    digest, time.time(), task_id))
        db.commit()
    return file_id


def _download_pexels_background(query: str, workflow_id: str) -> str:
    if not PEXELS_API_KEY:
        raise RuntimeError("Configura PEXELS_API_KEY para la producción distribuida.")
    search = requests.get("https://api.pexels.com/videos/search",
        params={"query": query, "orientation": "portrait", "per_page": 5},
        headers={"Authorization": PEXELS_API_KEY}, timeout=(10, 30))
    search.raise_for_status()
    video_url = _find_video_url(search.json())
    response = requests.get(video_url, stream=True, timeout=(10, 90))
    response.raise_for_status()
    max_bytes = PEXELS_MAX_DOWNLOAD_MB * 1024 * 1024
    declared = int(response.headers.get("Content-Length", "0") or 0)
    if declared > max_bytes:
        response.close()
        raise ValueError(f"Vídeo Pexels supera {PEXELS_MAX_DOWNLOAD_MB} MB")
    folder = SALIDA_DIR / workflow_id
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "fondo.mp4"
    total = 0
    try:
        with target.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Vídeo Pexels supera {PEXELS_MAX_DOWNLOAD_MB} MB")
                out.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        response.close()
    return _store_master_file(target, workflow_id)


# Motores posibles para cada fase del short, por orden de preferencia. Se usa el primero que tenga
# algún nodo vivo capaz (PC, PS4 o móvil). Los móviles no tienen motor de montaje (FFmpeg) en la APK,
# así que el render final solo lo hace un nodo con FFmpeg.
# Texto: primero los móviles con IA ligera (node_text) para no cargar al Packard Bell, que es el cerebro;
# el Kali (script) solo escribe si no hay ningún móvil capaz conectado.
PHASE_OPTIONS = {"script": ("node_text", "script"), "audio": ("node_audio", "audio"),
                 "assets": ("assets", "node_video"), "render": ("render",)}


def _template_render_node() -> str:
    """Nodo vivo que sabe montar la plantilla (agente nuevo); la PS4 primero, luego el que tenga más CPU."""
    with cluster.connect() as db:
        nodes = cluster.live_nodes_for(db, "render")
    best = []
    for node in nodes:
        node = dict(node)
        meta = json.loads(node.get("metadata") or "{}")
        bench = meta.get("benchmark") if isinstance(meta, dict) else {}
        tools = (bench or {}).get("tools") or []
        if "plantilla" in tools:
            best.append(("ps4" not in str(node.get("name", "")).lower(), -int((bench or {}).get("cpu_cores") or 0), node["id"]))
    return sorted(best)[0][2] if best else ""


def _phase_kind(phase: str) -> str:
    options = PHASE_OPTIONS[phase]
    with cluster.connect() as db:
        for kind in options:
            if cluster.live_nodes_for(db, kind):
                return kind
    return options[-1] if phase in {"audio", "script"} else options[0]


def _result_text(result: dict) -> str:
    """Texto de una tarea: los PCs lo devuelven en «output»; los móviles, como archivo .txt."""
    if result.get("output"):
        return str(result["output"])
    file_id = (result.get("artifact") or {}).get("file_id")
    if not file_id:
        return ""
    with cluster.connect() as db:
        row = db.execute("SELECT path FROM files WHERE id=?", (file_id,)).fetchone()
    return Path(row["path"]).read_text(encoding="utf-8", errors="ignore") if row else ""


SCRIPT_SPLIT_MAX = int(os.getenv("SCRIPT_SPLIT_MAX", "3"))
SCRIPT_PART_ROLES = ("el GANCHO: escenas que enganchan en los primeros segundos y plantean el misterio",
                     "el DESARROLLO: datos o pasos concretos y sorprendentes",
                     "el DESENLACE: la respuesta o giro final que cierra la historia")


def _text_slots() -> list[str]:
    """Nodos-obreros vivos capaces de escribir (sin contar el Packard Bell), como tipos de tarea."""
    with cluster.connect() as db:
        phones = len(cluster.live_nodes_for(db, "node_text"))
        pcs = len([n for n in cluster.live_nodes_for(db, "script") if not cluster.is_master_node(n)])
    return ["node_text"] * phones + ["script"] * pcs


def _json_block(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start:end + 1]) if start >= 0 and end > start else {}
    return data if isinstance(data, dict) else {}


def _text_task(kind: str, instruction: str, context: str, title: str, ai_provider: str, ai_model: str,
               extra: dict | None = None) -> str:
    if kind == "node_text":
        payload = {"instruction": instruction + "\n\n" + context, **(extra or {})}
        return cluster.submit_task(TaskSubmission(kind="node_text", priority=2, payload=payload))["task_id"]
    task_id = cluster.create_department_task(WorkTaskSubmission(
        department="script", title=title, instructions=instruction, context=context,
        priority=2, ai_provider=ai_provider, ai_model=ai_model or SCRIPT_MODEL))["task_id"]
    if extra:
        with cluster.connect() as db:
            row = db.execute("SELECT payload FROM tasks WHERE id=?", (task_id,)).fetchone()
            db.execute("UPDATE tasks SET payload=? WHERE id=?",
                       (json.dumps({**json.loads(row["payload"]), **extra}), task_id))
            db.commit()
    return task_id


def _start_script(topic: str, context: str, ai_provider: str, ai_model: str) -> str:
    """Guion repartido: con 2+ obreros capaces se trocea por partes (gancho/desarrollo/desenlace) en paralelo;
    con 0-1 lo escribe un solo nodo. La parte 1 lleva la lista de partes y recibe el guion ensamblado."""
    slots = _text_slots()[:SCRIPT_SPLIT_MAX]
    title = f"Guion Short: {topic[:100]}"
    if len(slots) < 2:
        kind = slots[0] if slots else "script"
        return _text_task(kind, SCRIPT_INSTRUCTIONS.format(topic=topic), context, title, ai_provider, ai_model)
    n = len(slots)
    roles = SCRIPT_PART_ROLES if n == 3 else (SCRIPT_PART_ROLES[0] + " y " + SCRIPT_PART_ROLES[1],
                                              SCRIPT_PART_ROLES[2])
    ids = []
    for i, (kind, role) in enumerate(zip(slots, roles)):
        head = ('"titulo" (gancho en mayúsculas, máx. 8 palabras), "subtitulo", "personaje" (narrador inventado), '
                if i == 0 else "")
        tail = '"cta" (3 a 6 palabras), ' if i == n - 1 else ""
        instruction = (f"Escribes la PARTE {i + 1} de {n} del guion de un YouTube Short de 30-40 s sobre: {topic}.\n"
                       f"Tu parte es {role}. Otros nodos escriben el resto en paralelo; no repitas sus partes.\n"
                       f"Devuelve SOLO un objeto JSON válido, sin markdown, con: {head}{tail}"
                       '"escenas": lista de 2 objetos con "texto" (1-2 frases, 12-22 palabras), "etiqueta" '
                       '(2-5 palabras en mayúsculas) y "busqueda" (2-3 palabras EN INGLÉS para vídeo de fondo)'
                       + (', "busqueda_video" (2-3 palabras en inglés)' if i == 0 else "")
                       + ". Español natural, sin emojis.")
        ids.append(_text_task(kind, instruction, context, f"{title} · parte {i + 1}/{n}", ai_provider, ai_model,
                              {"script_part": i + 1}))
    with cluster.connect() as db:
        row = db.execute("SELECT payload FROM tasks WHERE id=?", (ids[0],)).fetchone()
        db.execute("UPDATE tasks SET payload=? WHERE id=?",
                   (json.dumps({**json.loads(row["payload"]), "script_parts": ids}), ids[0]))
        db.commit()
    return ids[0]


def _assemble_script(first_id: str) -> None:
    """Si el guion se repartió, espera todas las partes, las une y guarda el guion completo en la parte 1."""
    with cluster.connect() as db:
        row = db.execute("SELECT payload,result FROM tasks WHERE id=?", (first_id,)).fetchone()
    parts = json.loads(row["payload"] or "{}").get("script_parts") if row else None
    if not parts or json.loads(row["result"] or "{}").get("assembled"):
        return
    merged: dict = {"escenas": []}
    for task_id in parts:
        data = _json_block(_result_text(_workflow_task(task_id, reviewed=False)))
        merged["escenas"] += [e for e in data.get("escenas") or [] if isinstance(e, dict)]
        for key in ("titulo", "subtitulo", "personaje", "cta", "busqueda_video"):
            if data.get(key) and not merged.get(key):
                merged[key] = data[key]
    with cluster.connect() as db:
        db.execute("UPDATE tasks SET result=? WHERE id=?",
                   (json.dumps({"output": json.dumps(merged, ensure_ascii=False), "assembled": True,
                                "parts": parts}, ensure_ascii=False), first_id))
        db.commit()


def run_distributed_short(workflow_id: str, topic: str, ai_provider: str = "local", ai_model: str = "",
                          require_master_review: bool = True):
    try:
        # Al reanudar tras un reinicio del máster se reutilizan las tareas ya creadas.
        with cluster.connect() as db:
            row = db.execute("SELECT * FROM shorts_workflows WHERE id=?", (workflow_id,)).fetchone()
        existing = dict(row) if row else {}
        _workflow_update(workflow_id, status="RUNNING", stage="GUION")
        options = json.loads(existing.get("options") or "{}")
        script_context = ("Formato de guía o historia corta: gancho fuerte en la primera escena, datos o pasos "
                          "concretos en las siguientes y cierre con llamada a la acción. Apto para público general.")
        persona = media_library.script_persona(options.get("personaje", ""), options.get("idioma", ""))
        if persona:
            script_context += "\n" + persona
        script_task = {"task_id": existing.get("script_task_id") or _start_script(topic, script_context, ai_provider, ai_model)}
        _workflow_update(workflow_id, script_task_id=script_task["task_id"])
        _assemble_script(script_task["task_id"])
        if require_master_review:
            _workflow_update(workflow_id, stage="APROBACION_GUION")
        script_result = _workflow_task(script_task["task_id"], reviewed=require_master_review)
        from utils import parse_script
        script = parse_script(_result_text(script_result))
        narrator = media_library.character(options.get("personaje", ""))
        if narrator:
            script["personaje"] = narrator["name"]
        voice = media_library.voice_for(options.get("personaje", ""), options.get("voz", ""),
                                        options.get("idioma", ""), TTS_VOICE)
        _workflow_update(workflow_id, stage="AUDIO")
        audio_kind = _phase_kind("audio")
        audio_task = {"task_id": existing["audio_task_id"]} if existing.get("audio_task_id") else cluster.submit_task(TaskSubmission(
            kind=audio_kind, priority=2,
            payload=({"instruction": script["locucion"][:4000]} if audio_kind == "node_audio"
                     else {"text": script["locucion"], "voice": voice})))
        _workflow_update(workflow_id, audio_task_id=audio_task["task_id"])
        if require_master_review:
            _workflow_update(workflow_id, stage="APROBACION_AUDIO")
        audio_result = _workflow_task(audio_task["task_id"], reviewed=require_master_review)
        audio_file_id = (audio_result.get("artifact") or {}).get("file_id")
        if not audio_file_id:
            raise RuntimeError("El nodo Senior no devolvió el archivo de audio.")
        # Fondos: clips de Pixabay/Pexels, uno por escena, descargados por el máster. Sin clave, la plantilla
        # usa su fondo animado propio.
        video_file_ids = []
        if stock_media.available():
            _workflow_update(workflow_id, stage="BUSCANDO_VÍDEO_EN_NODO")
            queries = [e.get("busqueda") or script["busqueda_video"] for e in script["escenas"]] or [script["busqueda_video"]]
            folder = SALIDA_DIR / workflow_id / "clips"
            for index, query in enumerate(queries[:6]):
                # Un clip por escena; si el banco no tiene vídeo, una imagen de la biblioteca hecha clip.
                clips = stock_media.clips_for([query], folder / f"escena{index}", limit=1)
                if not clips:
                    clips = [_image_clip(img, folder / f"imagen{index}.mp4") for img in media_library.images_for(query)]
                video_file_ids += [_store_master_file(c, workflow_id) for c in clips if c]
        _workflow_update(workflow_id, stage="RENDER")
        render_task = {"task_id": existing["render_task_id"]} if existing.get("render_task_id") else cluster.submit_task(TaskSubmission(
            kind="render",
            payload={"audio_file_id": audio_file_id, "video_file_ids": video_file_ids,
                     "target_node_id": _template_render_node() or None,
                     # Compatibilidad con agentes viejos sin plantilla: montaje simple con el primer clip.
                     "video_file_id": video_file_ids[0] if video_file_ids else None,
                     "subtitle_text": script["locucion"],
                     "template": {k: script[k] for k in ("titulo", "subtitulo", "personaje", "escenas", "locucion", "cta")}
                                 | {"canal": SHORT_CHANNEL}},
            priority=2))
        _workflow_update(workflow_id, render_task_id=render_task["task_id"])
        render_result = _workflow_task(render_task["task_id"])
        artifact = (render_result.get("artifact") or {}).get("file_id")
        if not artifact:
            raise RuntimeError("El nodo Senior no devolvió el MP4 final.")
        with cluster.connect() as db:
            file_row = db.execute("SELECT path FROM files WHERE id=?", (artifact,)).fetchone()
        if not file_row:
            raise RuntimeError("No se encuentra el MP4 devuelto por el nodo.")
        output_dir = SALIDA_DIR / workflow_id
        output_dir.mkdir(parents=True, exist_ok=True)
        final_path = output_dir / "SHORT_FINAL.mp4"
        synapse.copy_to_production(file_row["path"], final_path, workflow_id)
        _workflow_update(workflow_id, status="COMPLETED", stage="FINALIZADO",
                         result={"job_id": workflow_id, "archivo": str(final_path),
                                 "titulo": script["titulo"]})
    except Exception as exc:
        _workflow_update(workflow_id, status="FAILED", stage="ERROR", error=str(exc)[:1500])


@app.post("/crear-short-distribuido", status_code=202,
          dependencies=[Depends(require_master_token)])
def lanzar_short_distribuido(request: ShortRequest, background: BackgroundTasks):
    if request.ai_provider == "cloud":
        request = request.model_copy(update={"ai_provider": "local", "ai_model": ""})
    workflow_id, now = str(uuid.uuid4()), time.time()
    with cluster.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM evolution_holds WHERE device='*'").fetchone():
            raise HTTPException(409, "Hay mantenimiento de EVOLUTION en curso.")
        db.execute("""INSERT INTO shorts_workflows(id,topic,status,stage,created_at,updated_at,require_review,options)
                      VALUES(?,?,'QUEUED','EN_COLA',?,?,?,?)""",
                   (workflow_id, request.tema.strip(), now, now, int(request.require_master_review),
                    json.dumps({"personaje": request.personaje.lstrip("@"), "voz": request.voz, "idioma": request.idioma})))
        db.commit()
    background.add_task(run_distributed_short, workflow_id, request.tema.strip(), request.ai_provider, request.ai_model,
                        request.require_master_review)
    return {"job_id": workflow_id, "workflow_id": workflow_id,
            "estado": "EN_COLA", "modo": "distribuido"}


@app.get("/api/network", dependencies=[Depends(require_master_token)])
def network_overview():
    """Topología LAN y contribución real de cada nodo a las tareas activas."""
    now = time.time()
    with cluster.connect() as db:
        nodes = db.execute("SELECT * FROM nodes ORDER BY name").fetchall()
        assignments = db.execute("SELECT node_id,department FROM node_departments").fetchall()
        tasks = db.execute("""SELECT t.id,t.kind,t.status,t.assigned_node,t.created_at,t.updated_at,
                              t.payload,n.name AS node_name
                              FROM tasks t LEFT JOIN nodes n ON n.id=t.assigned_node
                              ORDER BY t.created_at DESC LIMIT 100""").fetchall()
    departments = {}
    for item in assignments:
        departments.setdefault(item["node_id"], []).append(item["department"])
    return {
        "server": {"name": os.uname().nodename if hasattr(os, "uname") else "MASTER SERVER", "status": "online"},
        "factory": {"name": "Fábrica Shorts IA", "status": "online"},
        "nodes": [{
            "id": n["id"], "name": n["name"], "role": n["role"],
            "status": "online" if n["status"] != "offline" and now - n["last_seen"] < 90 else "offline",
            "last_seen": n["last_seen"], "active_tasks": n["active_tasks"],
            "capabilities": json.loads(n["capabilities"]),
            "departments": departments.get(n["id"], []),
            "metadata": json.loads(n["metadata"] or "{}")
        } for n in nodes],
        "tasks": [{
            "id": t["id"], "kind": t["kind"], "status": t["status"],
            "node_id": t["assigned_node"], "node_name": t["node_name"],
            "created_at": t["created_at"], "payload": json.loads(t["payload"] or "{}")
        } for t in tasks]
    }


@app.get("/studio", include_in_schema=False)
def studio_panel():
    """GÉNESIS MASTER STUDIO: panel del cerebro máster con datos reales del clúster."""
    return FileResponse(BASE_DIR / "static" / "studio.html")


STUDIO_STAGES = (("script", "script_task_id"), ("audio", "audio_task_id"),
                 ("assets", "assets_task_id"), ("render", "render_task_id"))


@app.get("/api/studio/overview", dependencies=[Depends(require_master_token)])
def studio_overview():
    """Proyecto actual, etapas, nodos, tareas y tráfico Synapse. Sin valores inventados:
    lo que no se mide se devuelve como null o lista vacía."""
    data = network_overview()
    project = None
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM shorts_workflows ORDER BY created_at DESC LIMIT 1").fetchone()
        if row:
            stages = []
            for kind, column in STUDIO_STAGES:
                task = None
                if row[column]:
                    task = db.execute("""SELECT t.id,t.status,t.updated_at,t.assigned_node,n.name AS node_name,
                                         r.decision AS review FROM tasks t
                                         LEFT JOIN nodes n ON n.id=t.assigned_node
                                         LEFT JOIN master_task_reviews r ON r.task_id=t.id
                                         WHERE t.id=?""", (row[column],)).fetchone()
                result_row = db.execute("SELECT result FROM tasks WHERE id=? AND status='completed'",
                                        (row[column],)).fetchone() if row[column] else None
                stage = {"kind": kind, "task_id": row[column],
                         # El MP4 de una fase ya hecha se ve en el visor aunque la producción no haya cerrado.
                         "result": {"artifact": (json.loads(result_row["result"] or "{}").get("artifact") or {})}
                                   if result_row else None,
                         "status": task["status"] if task else None,
                         "node_name": task["node_name"] if task else None,
                         "review": task["review"] if task else None}
                if kind == "assets" and not row[column]:
                    # Los fondos los descarga el máster (Pixabay/Pexels) o los pone la plantilla: sin tarea.
                    stage.update(engine="master", node_name="Máster · " + (stock_media.provider_name() or "fondo animado"))
                    if row["stage"] in ("RENDER", "FINALIZADO") or row["status"] == "COMPLETED":
                        stage.update(status="completed", review="approved")
                    elif row["stage"] == "BUSCANDO_VÍDEO_EN_NODO":
                        stage["status"] = "running"
                stages.append(stage)
            project = {"id": row["id"], "topic": row["topic"], "status": row["status"],
                       "stage": row["stage"], "error": row["error"], "created_at": row["created_at"],
                       "updated_at": row["updated_at"], "stages": stages,
                       "has_video": row["status"] == "COMPLETED" and bool(row["result"])}
    try:
        view = synapse.snapshot()
        active = view["active"]
    except Exception:
        active = []
    with cluster.connect() as db:
        pending_kinds = [r["kind"] for r in db.execute(
            "SELECT DISTINCT kind FROM tasks WHERE status='queued' AND kind NOT LIKE 'node_%'").fetchall()]
        missing = cluster.kinds_without_node(db, pending_kinds)
        if project and project["status"] in ("QUEUED", "RUNNING"):
            for stage in project["stages"]:
                if stage["status"] == "completed" or stage.get("engine") == "master":
                    continue
                actual = db.execute("SELECT kind FROM tasks WHERE id=?", (stage["task_id"],)).fetchone() if stage["task_id"] else None
                options = (actual["kind"],) if actual else PHASE_OPTIONS[stage["kind"]]
                stage["engine"] = actual["kind"] if actual else None
                if not any(cluster.live_nodes_for(db, k) for k in options):
                    missing.append(stage["kind"])
        # Los motores de móvil se muestran con el nombre de su fase.
        alias = {"node_audio": "audio", "node_video": "assets", "node_text": "script", "node_image": "assets"}
        data["missing_nodes"] = list(dict.fromkeys(alias.get(k, k) for k in missing))
        data["stock_provider"] = stock_media.provider_name()
        if project and project["status"] == "RUNNING":
            for stage in project["stages"]:
                if stage["status"] == "completed" and stage["review"] is None:
                    row = db.execute("SELECT result FROM tasks WHERE id=?", (stage["task_id"],)).fetchone()
                    stage["awaiting_review"] = True
                    stage["result"] = json.loads(row["result"] or "{}") if row else {}
    data["project"] = project
    data["synapse"] = {"active": len(active),
                       "rate_in": sum(t["rate"] for t in active if t["destination"] == synapse.CENTRAL),
                       "rate_out": sum(t["rate"] for t in active if t["origin"] == synapse.CENTRAL)}
    data["now"] = time.time()
    return data


class StudioChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class StudioChatRequest(BaseModel):
    messages: list[StudioChatMessage] = Field(min_length=1, max_length=20)


@app.post("/api/studio/chat", dependencies=[Depends(require_master_token)])
def studio_chat(body: StudioChatRequest):
    """Conversación con la IA local del máster (Ollama). Nada sale de la red local."""
    model = os.getenv("STUDIO_CHAT_MODEL") or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    system = ("Eres GÉNESIS, la IA local del estudio de producción de vídeo. Responde en español, "
              "de forma breve y práctica. No inventes datos, cifras ni fuentes; si no sabes algo, dilo.")
    try:
        response = requests.post(
            os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat",
            json={"model": model, "stream": False,
                  "messages": [{"role": "system", "content": system}] + [m.model_dump() for m in body.messages],
                  "options": {"num_predict": 700}},
            timeout=(5, 180), allow_redirects=False)
        response.raise_for_status()
        reply = response.json()["message"]["content"].strip()
        if not reply:
            raise ValueError("empty")
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "La IA local (Ollama) no responde. Comprueba que está en marcha y el modelo descargado.")
    return {"reply": reply, "model": model}


@app.get("/api/studio/projects", dependencies=[Depends(require_master_token)])
def studio_projects():
    """Últimas producciones distribuidas (shorts) con su estado real."""
    with cluster.connect() as db:
        rows = db.execute("""SELECT id,topic,status,stage,error,created_at,updated_at,
                             (status='COMPLETED' AND result IS NOT NULL) AS has_video
                             FROM shorts_workflows ORDER BY created_at DESC LIMIT 30""").fetchall()
    return {"projects": [dict(r) | {"has_video": bool(r["has_video"])} for r in rows]}


@app.delete("/api/studio/nodes/{node_id}", dependencies=[Depends(require_master_token)])
def studio_delete_node(node_id: str):
    """Elimina un nodo del clúster. Si era un Android vinculado por AutoLink, también se revoca
    la vinculación: tendrá que volver a emparejarse. El historial de tareas se conserva."""
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,120}", node_id):
        raise HTTPException(400, "Identificador de nodo no válido.")
    with closing(autolink.database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM nodes WHERE id=?", (node_id,)).fetchone():
            raise HTTPException(404, "Nodo desconocido.")
        if db.execute("SELECT 1 FROM tasks WHERE assigned_node=? AND status='running'", (node_id,)).fetchone():
            raise HTTPException(409, "El nodo tiene una tarea en ejecución. Espera a que termine o cancélala antes de borrarlo.")
        db.execute("DELETE FROM node_departments WHERE node_id=?", (node_id,))
        db.execute("DELETE FROM nodes WHERE id=?", (node_id,))
        db.execute("UPDATE autolink SET approved=-1,code='' WHERE id=?", (node_id,))
    return {"ok": True, "node_id": node_id}


class StudioPairingApproval(BaseModel):
    code: str = Field(pattern=r"^[0-9]{8}$")
    challenge: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class StudioPairingRejection(BaseModel):
    challenge: str = Field(pattern=r"^[a-f0-9]{32}$")


@app.get("/api/studio/pairing", dependencies=[Depends(require_admin_token)])
def studio_pairing_requests():
    """Móviles que piden unirse al clúster (AutoLink). Se aprueban con el código de 8 cifras de su pantalla."""
    return {"requests": autolink.pending_nodes()["requests"]}


@app.post("/api/studio/pairing/{node_id}/approve", dependencies=[Depends(require_admin_token)])
def studio_pairing_approve(node_id: str, body: StudioPairingApproval):
    return autolink.approve_node(node_id, code=body.code, challenge=body.challenge)


@app.post("/api/studio/pairing/{node_id}/reject", dependencies=[Depends(require_admin_token)])
def studio_pairing_reject(node_id: str, body: StudioPairingRejection):
    import pairing
    with closing(autolink.database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        pairing.reject(db, "node", node_id, body.challenge, time.time())
    return {"ok": True}


@app.get("/api/studio/ai", dependencies=[Depends(require_master_token)])
def studio_ai_status():
    """Estado de la IA local del máster: si el contenedor alcanza Ollama y qué modelos hay."""
    url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("STUDIO_CHAT_MODEL") or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    try:
        response = requests.get(url + "/api/tags", timeout=(3, 5), allow_redirects=False)
        response.raise_for_status()
        models = [m.get("name") for m in response.json().get("models", []) if m.get("name")]
        return {"reachable": True, "url": url, "model": model, "models": models,
                "model_installed": model in models}
    except (requests.RequestException, ValueError, AttributeError):
        return {"reachable": False, "url": url, "model": model, "models": [], "model_installed": False}


@app.get("/trabajos-distribuidos/{workflow_id}",
         dependencies=[Depends(require_master_token)])
def estado_short_distribuido(workflow_id: str):
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM shorts_workflows WHERE id=?", (workflow_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Producción distribuida no encontrada.")
    data = dict(row)
    data["resultado"] = json.loads(data["result"]) if data["result"] else None
    data.pop("result", None)
    task_ids = [data.get("script_task_id"), data.get("audio_task_id"), data.get("assets_task_id"), data.get("render_task_id")]
    task_ids = [task_id for task_id in task_ids if task_id]
    contributions = []
    if task_ids:
        placeholders = ",".join("?" for _ in task_ids)
        with cluster.connect() as db:
            query = ("SELECT t.id,t.kind,t.status,t.assigned_node,n.name AS node_name "
                     "FROM tasks t LEFT JOIN nodes n ON n.id=t.assigned_node "
                     "WHERE t.id IN (" + placeholders + ")")
            rows = db.execute(query, task_ids).fetchall()
        for row in rows:
            contributions.append({
                "task_id": row["id"], "kind": row["kind"], "status": row["status"],
                "node_id": row["assigned_node"], "node_name": row["node_name"] or "Nodo pendiente"
            })
    data["contributions"] = contributions
    data["contributing_nodes"] = sorted({item["node_name"] for item in contributions if item["node_id"]})
    return data


@app.get("/descargas-distribuidas/{workflow_id}",
         dependencies=[Depends(require_master_token)])
def descargar_short_distribuido(workflow_id: str):
    if not re.fullmatch(r"[a-f0-9-]{36}", workflow_id):
        raise HTTPException(400, "Identificador no válido.")
    target = (SALIDA_DIR / workflow_id / "SHORT_FINAL.mp4").resolve()
    if SALIDA_DIR not in target.parents or not target.is_file():
        raise HTTPException(404, "El vídeo todavía no está disponible.")
    return synapse.MeteredFile(target, origin=synapse.CENTRAL, destination="production-client",
                               task_id=workflow_id, media_type="video/mp4", filename=f"short-{workflow_id}.mp4")


def synapse_topology():
    network = network_overview()
    transfer_view = synapse.snapshot()
    transfer_nodes = {t[key] for t in transfer_view["active"] + transfer_view["history"]
                      for key in ("origin", "destination")}
    if "github-releases" in transfer_nodes:
        network["nodes"].append({"id":"github-releases","name":"GitHub Releases","status":"external","metadata":{}})
    if any(device.startswith("master-") for device in transfer_nodes):
        with cluster.connect() as db:
            for device in db.execute("SELECT id,name FROM device_tokens WHERE role='master' AND revoked_at IS NULL"):
                if device["id"] in transfer_nodes:
                    network["nodes"].append({"id":device["id"],"name":device["name"],"status":"online","metadata":{}})
    for node in network["nodes"]:
        metadata = node.pop("metadata")
        benchmark = metadata.get("benchmark") or {}
        node["telemetry"] = telemetry.measured_fields(metadata.get("telemetry") or benchmark.get("telemetry") or {})
    for task in network["tasks"]:
        task.pop("payload", None)
    if sentinel.enabled():
        with cluster.connect() as db:
            identities = {row["node"]: row for row in db.execute("SELECT node,status,expires FROM sentinel_identities")}
        for node in network["nodes"]:
            identity = identities.get(node["id"])
            if identity:
                state = identity["status"]
                if state == "active" and identity["expires"] <= time.time():
                    state = "expired"
                node["sentinel_status"] = state
                if state != "active":
                    node["status"] = "offline"
        network["sentinel_incidents"] = sentinel.incidents()
    with cluster.connect() as db:
        stats = db.execute("""SELECT assigned_node,COUNT(*) AS completed,
                             AVG(updated_at-created_at) AS mean_elapsed_seconds
                             FROM tasks WHERE status='completed' AND assigned_node IS NOT NULL
                             GROUP BY assigned_node""").fetchall()
        workflows = db.execute("""SELECT id,status,stage,created_at,updated_at FROM shorts_workflows
                                  ORDER BY updated_at DESC LIMIT 50""").fetchall()
    return {"type": "topology", **network, "workflows": [dict(row) for row in workflows],
            "performance": {row["assigned_node"]: dict(row) for row in stats},
            "central_telemetry": telemetry.measured_fields(telemetry.sample(SALIDA_DIR))}


# Distributed mobile jobs: persisted in the existing Redis service.
from fastapi.responses import Response

class NodeRegistration(BaseModel):
    nombre: str = Field(min_length=1,max_length=80)
    rol: str = Field(pattern="^(audio|video|master)$")

class MobileJob(BaseModel):
    nodo: str
    tipo: str = Field(pattern="^(audio|video)$")
    texto: str = Field(min_length=1,max_length=2000)

def mobile_db():
    return celery_app.backend.client

def node_auth(node_id, authorization):
    raw = mobile_db().get("studio:node:" + node_id)
    if not raw:
        raise HTTPException(401,"Nodo desconocido")
    node = json.loads(raw)
    token = (authorization or "").removeprefix("Bearer ")
    if not secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(),node["hash"]):
        raise HTTPException(401,"Token incorrecto")
    return node

@app.post("/api/mobile/nodes",dependencies=[Depends(require_master_token)])
def register_node(body: NodeRegistration):
    node_id = uuid.uuid4().hex
    token = secrets.token_urlsafe(32)
    mobile_db().set("studio:node:"+node_id,json.dumps(dict(nombre=body.nombre,rol=body.rol,hash=hashlib.sha256(token.encode()).hexdigest())))
    return {"id":node_id,"token":token}

@app.get("/api/mobile/nodes",dependencies=[Depends(require_master_token)])
def list_mobile_nodes():
    db=mobile_db()
    result=[]
    for key in db.scan_iter(match="studio:node:*"):
        raw=db.get(key)
        if raw:
            node=json.loads(raw)
            node.pop("hash",None)
            node["id"]=key.decode().split(":")[-1]
            node["online"]=bool(db.exists("studio:online:"+node["id"]))
            result.append(node)
    return result

@app.post("/api/mobile/jobs",dependencies=[Depends(require_master_token)])
def create_mobile_job(body: MobileJob):
    db=mobile_db()
    raw=db.get("studio:node:"+body.nodo)
    if not raw or json.loads(raw)["rol"] not in (body.tipo,"master"):
        raise HTTPException(400,"Nodo incompatible")
    job=uuid.uuid4().hex
    data=dict(id=job,nodo=body.nodo,tipo=body.tipo,texto=body.texto,estado="EN_COLA")
    db.set("studio:job:"+job,json.dumps(data))
    db.rpush("studio:queue:"+body.nodo,job)
    return data

@app.get("/api/mobile/nodes/{node_id}/next")
def next_mobile_job(node_id: str, authorization: str | None=Header(default=None)):
    node_auth(node_id,authorization)
    db=mobile_db()
    db.setex("studio:online:"+node_id,20,"1")
    job=db.lindex("studio:queue:"+node_id,0)
    if not job:
        return Response(status_code=204)
    data=json.loads(db.get("studio:job:"+job.decode()))
    data["estado"]="EJECUTANDO"
    db.set("studio:job:"+data["id"],json.dumps(data))
    return data

@app.put("/api/mobile/nodes/{node_id}/jobs/{job_id}")
async def finish_mobile_job(node_id: str,job_id: str,request: Request,authorization: str | None=Header(default=None)):
    node_auth(node_id,authorization)
    db=mobile_db()
    raw=db.get("studio:job:"+job_id)
    if not raw:
        raise HTTPException(404)
    data=json.loads(raw)
    if data["nodo"]!=node_id or data["estado"]!="EJECUTANDO":
        raise HTTPException(409)
    folder=SALIDA_DIR/job_id
    folder.mkdir(parents=True,exist_ok=True)
    suffix=".wav" if data["tipo"]=="audio" else ".mp4"
    temp=folder/"upload.tmp"
    size=0
    try:
        with temp.open("wb") as out:
            async for chunk in request.stream():
                size+=len(chunk)
                if size>100*1024*1024:
                    raise HTTPException(413)
                out.write(chunk)
        if size<44:
            raise HTTPException(400,"Archivo vacío")
        temp.replace(folder/("resultado"+suffix))
    finally:
        temp.unlink(missing_ok=True)
    data["estado"]="COMPLETADO"
    db.set("studio:job:"+job_id,json.dumps(data))
    db.lrem("studio:queue:"+node_id,0,job_id)
    return data

@app.get("/api/mobile/jobs/{job_id}",dependencies=[Depends(require_master_token)])
def mobile_job_status(job_id: str):
    raw=mobile_db().get("studio:job:"+job_id)
    if not raw:
        raise HTTPException(404)
    return json.loads(raw)

@app.get("/api/mobile/jobs/{job_id}/file",dependencies=[Depends(require_master_token)])
def mobile_job_file(job_id: str):
    data=mobile_job_status(job_id)
    if data["estado"]!="COMPLETADO":
        raise HTTPException(409)
    suffix=".wav" if data["tipo"]=="audio" else ".mp4"
    return FileResponse(SALIDA_DIR/data["id"]/("resultado"+suffix),filename="resultado"+suffix)
