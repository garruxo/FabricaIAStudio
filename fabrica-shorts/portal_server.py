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
    "GET": re.compile(r"/api/(estado|session|network|cluster/(departments|work/(tasks(/[^/]+/(artifact|council))?|reviews)|nodes/[^/]+/review-memory)|ai/nodes|intelligence/(overview|recommend|task-types)|production/queue|autolink/requests|autolink/mobile/nodes|impact/council/live/[^/]+)"),
    "PUT": re.compile(r"/api/(cluster/nodes/[^/]+/(departments|review-memory/[0-9]+)|production/queue)"),
    "POST": re.compile(r"/(crear-short-distribuido|api/(production/(queue|tasks/[^/]+/(retry|cancel))|cluster/work/tasks/[^/]+/(review|council|prerender|rewards)|ai/nodes/[^/]+/(models|ollama|select-model)|impact/(generate|council(/live)?)|autolink/requests/[^/]+/approve|autolink/mobile/nodes/[^/]+/(approve|reject)))"),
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
