"""Entrada HTTPS independiente: solo incorpora colaboradores, nunca expone la API maestra."""
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from maestro import join_page, download_join_installer

app = FastAPI(
    title="GENESIS Collaborator Portal",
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
