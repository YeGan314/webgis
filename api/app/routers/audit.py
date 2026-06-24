from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from psycopg import sql

from app.db import get_conn
from app.schemas import AuditLogCreate, AuditLogListResponse, AuditLogRead, UserRead
from app.security import require_permission

router = APIRouter(prefix="/audit", tags=["audit"])


def _to_log(row: dict) -> AuditLogRead:
    if isinstance(row.get("detail"), str):
        row["detail"] = json.loads(row["detail"])
    return AuditLogRead(**row)


@router.get("/logs", response_model=AuditLogListResponse)
def list_audit_logs(
    action: str | None = None,
    target_type: str | None = None,
    target_id: UUID | None = None,
    user_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _current_user: UserRead = Depends(require_permission("audit.view")),
) -> AuditLogListResponse:
    clauses = []
    params: list[object] = []
    if action:
        clauses.append(sql.SQL("action = %s"))
        params.append(action)
    if target_type:
        clauses.append(sql.SQL("target_type = %s"))
        params.append(target_type)
    if target_id:
        clauses.append(sql.SQL("target_id = %s"))
        params.append(target_id)
    if user_id:
        clauses.append(sql.SQL("user_id = %s"))
        params.append(user_id)
    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM ops.audit_logs {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM ops.audit_logs
                {}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()
    return AuditLogListResponse(items=[_to_log(dict(row)) for row in rows], total=total, limit=limit, offset=offset)


@router.post("/logs", response_model=AuditLogRead, status_code=status.HTTP_201_CREATED)
def create_audit_log(payload: AuditLogCreate) -> AuditLogRead:
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO ops.audit_logs (
                user_id, action, target_type, target_id, summary, detail, ip_address
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                payload.user_id,
                payload.action,
                payload.target_type,
                payload.target_id,
                payload.summary,
                json.dumps(payload.detail),
                payload.ip_address,
            ),
        ).fetchone()
    return _to_log(dict(row))
