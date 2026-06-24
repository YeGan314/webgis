from __future__ import annotations

from fastapi import APIRouter

from app.db import get_conn

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status")
def system_status() -> dict:
    with get_conn() as conn:
        db = conn.execute("SELECT current_database() AS database, version() AS version").fetchone()
        resources = conn.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE lifecycle_status = 'ingested') AS ingested,
                count(*) FILTER (WHERE publish_status = 'published') AS published,
                count(*) FILTER (WHERE agent_enabled = true) AS agent_enabled
            FROM app.data_resources
            """
        ).fetchone()
        tasks = conn.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE status = 'pending') AS pending,
                count(*) FILTER (WHERE status = 'running') AS running,
                count(*) FILTER (WHERE status = 'failed') AS failed
            FROM ops.tasks
            """
        ).fetchone()
        services = conn.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE status = 'published') AS published,
                count(*) FILTER (WHERE status = 'failed') AS failed,
                count(*) FILTER (WHERE status = 'offline') AS offline
            FROM app.service_endpoints
            """
        ).fetchone()
        agent_tools = conn.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE enabled = true) AS enabled
            FROM app.agent_tools
            """
        ).fetchone()
    return {
        "status": "ok",
        "database": {"name": db["database"], "version": db["version"].splitlines()[0]},
        "resources": dict(resources),
        "tasks": dict(tasks),
        "services": dict(services),
        "agent_tools": dict(agent_tools),
    }
