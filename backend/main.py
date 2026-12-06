import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import RAIZ
from backend.routes import api

app = FastAPI(title="Sentinela do El Niño", version="1.0.0")
app.include_router(api)
frontend = RAIZ / "frontend"
app.mount("/static", StaticFiles(directory=frontend, check_dir=False), name="static")


@app.exception_handler(psycopg.Error)
async def erro_banco(_request: Request, erro: psycopg.Error):
    logging.getLogger("uvicorn.error").error("Falha na consulta ao banco (%s)", type(erro).__name__)
    return JSONResponse(status_code=503, content={
        "detail": "Banco indisponível ou sem estrutura. Verifique a configuração e a importação."
    })


@app.exception_handler(RequestValidationError)
async def erro_validacao(_request: Request, erro: RequestValidationError):
    campos = sorted({str(item["loc"][-1]) for item in erro.errors() if item["loc"]})
    return JSONResponse(status_code=422, content={"detail": f"Revise os campos: {', '.join(campos)}."})


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(frontend / "index.html")
