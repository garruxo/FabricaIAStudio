"""Entrada HTTPS para invitaciones y AutoLink, sin acceso a la API maestra."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from maestro import join_page, download_join_installer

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
