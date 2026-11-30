import logging

import psycopg2
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from routes import router

log = logging.getLogger("uvicorn.error")

app = FastAPI(title="API des ventes", version="1.0.0")
app.include_router(router)


@app.exception_handler(psycopg2.OperationalError)
def database_unavailable(request: Request, error: psycopg2.OperationalError):
    # Le détail reste dans les logs pour ne pas être exposé au client.
    log.error("Base de données indisponible : %s", error)
    return JSONResponse(status_code=503, content={"detail": "base indisponible"})
