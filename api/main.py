from fastapi import FastAPI

from app.db import get_conn
from app.routers.agent import router as agent_router
from app.routers.audit import router as audit_router
from app.routers.auth import router as auth_router
from app.routers.ingest import router as ingest_router
from app.routers.quality import router as quality_router
from app.routers.resources import router as resources_router
from app.routers.services import router as services_router
from app.routers.system import router as system_router
from app.routers.tasks import router as tasks_router
from app.routers.users import router as users_router

app = FastAPI(title="WebGIS Data Management API")
app.include_router(agent_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(ingest_router, prefix="/api")
app.include_router(resources_router, prefix="/api")
app.include_router(services_router, prefix="/api")
app.include_router(system_router, prefix="/api")
app.include_router(tasks_router, prefix="/api")
app.include_router(quality_router, prefix="/api")
app.include_router(users_router, prefix="/api")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "webgis-api"}


@app.get("/api/health")
def api_health() -> dict[str, str]:
    return health()


@app.get("/api/health/db")
def db_health() -> dict[str, str]:
    with get_conn() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok", "service": "postgis"}


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "WebGIS API is running"}
