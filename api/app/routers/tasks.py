from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from psycopg import sql
from psycopg.errors import CheckViolation, ForeignKeyViolation

from app.db import get_conn
from app.schemas import TaskCreate, TaskListResponse, TaskRead, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _to_task(row: dict) -> TaskRead:
    for key in ("payload", "result"):
        if isinstance(row.get(key), str):
            row[key] = json.loads(row[key])
    return TaskRead(**row)


def _get_task_or_404(task_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM ops.tasks WHERE id = %s", (task_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return row


@router.get("", response_model=TaskListResponse)
def list_tasks(
    resource_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    task_type: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TaskListResponse:
    clauses: list[sql.Composable] = []
    params: list[object] = []
    if resource_id:
        clauses.append(sql.SQL("resource_id = %s"))
        params.append(resource_id)
    if status_filter:
        clauses.append(sql.SQL("status = %s"))
        params.append(status_filter)
    if task_type:
        clauses.append(sql.SQL("task_type = %s"))
        params.append(task_type)

    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM ops.tasks {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM ops.tasks
                {}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()

    return TaskListResponse(
        items=[_to_task(dict(row)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate) -> TaskRead:
    try:
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO ops.tasks (
                    task_type, resource_id, status, progress, message, payload,
                    started_at, finished_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    CASE WHEN %s = 'running' THEN now() ELSE NULL END,
                    CASE WHEN %s IN ('success', 'failed', 'canceled') THEN now() ELSE NULL END
                )
                RETURNING *
                """,
                (
                    payload.task_type,
                    payload.resource_id,
                    payload.status,
                    payload.progress,
                    payload.message,
                    json.dumps(payload.payload),
                    payload.status,
                    payload.status,
                ),
            ).fetchone()
    except ForeignKeyViolation as exc:
        raise HTTPException(status_code=404, detail="Related resource not found") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid task settings") from exc
    return _to_task(dict(row))


@router.get("/{task_id}", response_model=TaskRead)
def get_task(task_id: UUID) -> TaskRead:
    return _to_task(dict(_get_task_or_404(task_id)))


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(task_id: UUID, payload: TaskUpdate) -> TaskRead:
    data = payload.model_dump(exclude_unset=True)
    if "result" in data:
        data["result"] = json.dumps(data["result"])
    if not data:
        return get_task(task_id)

    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    if data.get("status") == "running":
        assignments.append(sql.SQL("started_at = COALESCE(started_at, now())"))
    if data.get("status") in {"success", "failed", "canceled"}:
        assignments.append(sql.SQL("finished_at = COALESCE(finished_at, now())"))

    params = list(data.values())
    params.append(task_id)

    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL("UPDATE ops.tasks SET {} WHERE id = %s RETURNING *").format(
                    sql.SQL(", ").join(assignments)
                ),
                params,
            ).fetchone()
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid task update") from exc

    if not row:
        raise HTTPException(status_code=404, detail="Task not found")
    return _to_task(dict(row))
