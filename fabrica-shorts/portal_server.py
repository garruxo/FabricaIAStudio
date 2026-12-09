"""HTTPS entrypoint for invitations, AutoLink and authenticated MASTER mobile routes."""
from contextlib import asynccontextmanager
import asyncio
import os
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from maestro import app as maestro_app, join_page, download_join_installer, synapse_topology
import master_link
import neural_node
import neural_core
import evolution
import synapse
import sentinel

from autolink import connect_node
from autolink_discovery import fingerprint


@asynccontextmanager
async def lifespan(app):
    app.state.autolink_fingerprint = fingerprint()

    async def refresh_evolution():
        while True:
            if Path(os.getenv("GENESIS_EVOLUTION_PUBLIC_KEY", "/nonexistent")).is_file():
                try:
                    await asyncio.to_thread(evolution.import_latest)
                except evolution.HTTPException:
                    pass  # Existing verified releases remain available during network outages.
            await asyncio.sleep(3600)

    task = asyncio.create_task(refresh_evolution())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(
    title="GENESIS Collaborator Portal",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def genesis_home():
    """Authenticated, read-only MASTER network entrypoint over HTTPS."""
    return HTMLResponse("""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GÉNESIS 2.0 · Centro de control</title>
<style>
:root{color-scheme:dark;font-family:system-ui,sans-serif;background:#101820;color:#edf4f5}
body{margin:0;padding:24px;max-width:1100px;margin-inline:auto}header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:1.6rem;margin-bottom:4px}p{color:#b4c6cc}.panel{background:#182631;border:1px solid #34505b;border-radius:14px;padding:20px;margin-top:18px}
input,button{padding:12px;border-radius:8px;font:inherit}input{background:#0b141a;border:1px solid #47616b;color:white;max-width:420px;width:100%;box-sizing:border-box}
button{background:#39c6a0;color:#09241c;border:0;cursor:pointer;font-weight:650}button:disabled{opacity:.5}
#nodes{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.node{background:#203441;border-radius:10px;padding:16px;overflow-wrap:anywhere}
small{color:#a7bdc5}#message{min-height:1.5em}
</style></head><body>
<header><div><h1>GÉNESIS 2.0</h1><p>Centro de control · Dispositivos reales de la red</p></div><small>Conexión HTTPS</small></header>
<section class="panel"><h2>Acceso MASTER</h2><p>Introduce tu credencial MASTER autorizada. No se almacena en el navegador.</p>
<input id="token" type="password" autocomplete="off" placeholder="Credencial MASTER" aria-label="Credencial MASTER">
<button id="connect">Conectar</button><p id="message" role="status">Pendiente de autenticación.</p></section>
<section class="panel"><h2>Nodos conectados</h2><div id="nodes"><p>Conecta el MASTER para consultar los nodos.</p></div></section>
<script>
const button=document.getElementById('connect'),message=document.getElementById('message'),nodes=document.getElementById('nodes');
button.addEventListener('click',async()=>{
 const token=document.getElementById('token').value.trim();
 if(!token){message.textContent='Introduce la credencial MASTER.';return;}
 button.disabled=true;message.textContent='Consultando el servidor…';nodes.replaceChildren();
 try{
  const response=await fetch('/master/api/network',{headers:{Authorization:'Bearer '+token},cache:'no-store'});
  if(!response.ok){message.textContent=response.status===403?'Credencial MASTER rechazada (403).':'Error de API: HTTP '+response.status;return;}
  const data=await response.json();message.textContent='Conectado al servidor.';
  const list=Array.isArray(data)?data:(Array.isArray(data.nodes)?data.nodes:(Array.isArray(data.devices)?data.devices:[]));
  if(!list.length){nodes.textContent='No hay nodos disponibles o la API no devuelve una lista de nodos.';return;}
  for(const node of list){
   const card=document.createElement('article');card.className='node';
   const title=document.createElement('strong');title.textContent=String(node.name||node.id||node.node_id||'Nodo');card.append(title);
   for(const key of ['role','status','ip','address']){
    if(node[key]!=null){const p=document.createElement('p');p.textContent=key+': '+String(node[key]);card.append(p);}
   }
   nodes.append(card);
  }
 }catch(e){message.textContent='No se pudo consultar la API: '+e.message;}
 finally{button.disabled=false;document.getElementById('token').value='';}
});
</script></body></html>""")


app.add_api_route(
    "/unirse/{code}", join_page,
    methods=["GET"], response_class=HTMLResponse,
    include_in_schema=False,
)
app.add_api_route(
    "/unirse/{code}", download_join_installer,
    methods=["POST"], include_in_schema=False,
)

app.add_api_route("/api/autolink/connect", connect_node, methods=["POST"])

app.add_api_route("/api/autolink/master/connect", master_link.enroll, methods=["POST"])

# The mobile transport exposes only the routes used by MASTER.
MOBILE_ROUTES = {
    "GET": re.compile(r"/api/(estado|session|network|orchestra/plans|cluster/(departments|work/(tasks(/[^/]+/(artifact|council))?|reviews)|nodes/[^/]+/review-memory)|ai/nodes|intelligence/(overview|recommend|task-types)|production/(queue|orders(/[^/]+(/references/[^/]+|/result)?)?)|autolink/requests|autolink/mobile/nodes|impact/council/live/[^/]+)"),
    "PUT": re.compile(r"/api/(cluster/(nodes/[^/]+/(departments|review-memory/[0-9]+)|work/orders/[^/]+)|production/(queue|orders/[^/]+/references))"),
    "POST": re.compile(r"/(crear-short-distribuido|api/(orchestra/plans(/[^/]+/approve)?|production/(queue|orders(/[^/]+/(plan|send|cancel|analyze|approve))?|tasks/[^/]+/(retry|cancel))|cluster/work/(orders|tasks/[^/]+/(review|council|prerender|rewards))|ai/nodes/[^/]+/(models|ollama|select-model)|impact/(generate|council(/live)?)|autolink/requests/[^/]+/approve|autolink/mobile/nodes/[^/]+/(approve|reject)))"),
    "DELETE": re.compile(r"/api/(autolink/nodes/[^/]+|cluster/nodes/[^/]+/review-memory/[0-9]+)"),
}


@app.websocket("/api/synapse/live")
async def synapse_live(websocket: WebSocket):
    await synapse.stream(websocket, master_link.authorized, synapse_topology)


# The same authenticated agent handlers can be used through the HTTPS listener.
AGENT_ROUTES = {
    "GET": re.compile(r"/api/cluster/(files/[^/]+|nodes/[^/]+/tasks/next)"),
    "PUT": re.compile(r"/api/cluster/files"),
    "POST": re.compile(r"/api/(cluster/(nodes/register|nodes/[^/]+/heartbeat|tasks/[^/]+/(complete|fail))|intelligence/nodes/[^/]+/benchmark)"),
}


class TransportAuthorization:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = scope["path"]
        mount = path.split("/", 2)[1]
        if (mount == "neural" or path.startswith(("/api/core/", "/api/evolution/"))) and request.url.scheme != "https":
            return await JSONResponse({"detail": "HTTPS requerido."}, status_code=403)(scope, receive, send)
        if mount in {"master", "agent"}:
            routes = MOBILE_ROUTES if mount == "master" else AGENT_ROUTES
            pattern = routes.get(request.method)
            if not pattern or not pattern.fullmatch(path.removeprefix("/" + mount)):
                return await JSONResponse({"detail": "Ruta no disponible."}, status_code=404)(scope, receive, send)
            if request.url.scheme != "https":
                return await JSONResponse({"detail": "HTTPS requerido."}, status_code=403)(scope, receive, send)
            if mount == "agent" and sentinel.enabled():
                try:
                    node = await run_in_threadpool(sentinel.linux_scope, request)
                except HTTPException as error:
                    return await JSONResponse({"detail":error.detail}, status_code=error.status_code)(scope, receive, send)
                request.state.sentinel_node = node
                scope["headers"] = [(k, v) for k, v in scope["headers"] if k != b"x-node-id"] + [(b"x-node-id", node.encode())]
            if mount == "master":
                if not await run_in_threadpool(master_link.authorized, request.headers.get("authorization")):
                    return await JSONResponse({"detail": "Credencial MASTER no válida o revocada."},
                                              status_code=403)(scope, receive, send)
                request.state.autolink_master = True
        await self.app(scope, receive, send)


app.include_router(neural_node.router)
app.include_router(neural_core.router)
app.include_router(evolution.router)
app.add_middleware(TransportAuthorization)
app.mount("/master", maestro_app)
app.mount("/agent", maestro_app)

maestro_app.add_api_route("/api/autolink/mobile/nodes", neural_core.mobile_requests, methods=["GET"])
maestro_app.add_api_route("/api/autolink/mobile/nodes/{node_id}/approve", neural_core.mobile_approve, methods=["POST"])
maestro_app.add_api_route("/api/autolink/mobile/nodes/{node_id}/reject", neural_core.mobile_reject, methods=["POST"])

maestro_app.add_api_route("/api/cluster/work/tasks/{task_id}/artifact", neural_core.mobile_artifact, methods=["GET"])

maestro_app.add_api_route("/api/cluster/work/orders", neural_core.mobile_order, methods=["POST"], status_code=202)
maestro_app.add_api_route("/api/cluster/work/orders/{task_id}", neural_core.update_mobile_order, methods=["PUT"])
