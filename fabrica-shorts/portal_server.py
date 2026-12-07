"""HTTPS entrypoint for invitations, AutoLink and authenticated MASTER mobile routes."""
from contextlib import asynccontextmanager
import re

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from maestro import app as maestro_app, join_page, download_join_installer
import master_link

from autolink import connect_node
from autolink_discovery import fingerprint


@asynccontextmanager
async def lifespan(app):
    app.state.autolink_fingerprint = fingerprint()
    yield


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
    "GET": re.compile(r"/api/(estado|session|network|cluster/departments|ai/nodes|intelligence/(overview|recommend|task-types)|production/queue|autolink/requests|impact/council/live/[^/]+)"),
    "PUT": re.compile(r"/api/(cluster/nodes/[^/]+/departments|production/queue)"),
    "POST": re.compile(r"/(crear-short-distribuido|api/(production/(queue|tasks/[^/]+/(retry|cancel))|ai/nodes/[^/]+/(models|ollama|select-model)|impact/(generate|council(/live)?)|autolink/requests/[^/]+/approve))"),
    "DELETE": re.compile(r"/api/autolink/nodes/[^/]+"),
}


@app.middleware("http")
async def authorize_mobile(request: Request, call_next):
    path = request.scope["path"]
    if path == "/master" or path.startswith("/master/"):
        pattern = MOBILE_ROUTES.get(request.method)
        if not pattern or not pattern.fullmatch(path.removeprefix("/master")):
            return JSONResponse({"detail": "Ruta no disponible."}, status_code=404)
        if request.url.scheme != "https" or not await run_in_threadpool(
                master_link.authorized, request.headers.get("authorization")):
            return JSONResponse({"detail": "Credencial MASTER no válida o revocada."}, status_code=403)
        request.state.autolink_master = True
    return await call_next(request)


app.mount("/master", maestro_app)
