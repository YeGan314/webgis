from __future__ import annotations

import json
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import sql
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation

from app.db import get_conn
from app.schemas import (
    IngestJobCreate,
    IngestJobListResponse,
    IngestJobRead,
    IngestJobUpdate,
    IngestRunResponse,
    TaskRead,
    UserRead,
)
from app.security import require_permission

router = APIRouter(prefix="/ingest", tags=["ingest"])

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def _load_json(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _safe_identifier(value: str, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]", "_", value.strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text or text[0].isdigit():
        text = fallback
    return text[:63]


def _assert_identifier(value: str, field: str) -> None:
    if not _IDENTIFIER_RE.match(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field}. Use letters, numbers and underscore, starting with a letter or underscore.",
        )


def _to_job(row: dict) -> IngestJobRead:
    row["import_options"] = _load_json(row.get("import_options")) or {}
    row["field_mapping"] = _load_json(row.get("field_mapping")) or {}
    return IngestJobRead(**row)


def _to_task(row: dict) -> TaskRead:
    row["payload"] = _load_json(row.get("payload")) or {}
    row["result"] = _load_json(row.get("result")) or {}
    return TaskRead(**row)


def _get_resource_or_404(resource_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.data_resources WHERE id = %s", (resource_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return row


def _get_job_or_404(job_id: UUID) -> IngestJobRead:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.ingest_jobs WHERE id = %s", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingest job not found")
    return _to_job(dict(row))


def _pg_type(data_type: str, is_geometry: bool) -> sql.Composable:
    if is_geometry:
        return sql.SQL("geometry")
    normalized = data_type.lower()
    if normalized in {"int", "integer", "int4"}:
        return sql.SQL("integer")
    if normalized in {"bigint", "int8", "long"}:
        return sql.SQL("bigint")
    if normalized in {"float", "double", "number", "numeric", "decimal", "real"}:
        return sql.SQL("double precision")
    if normalized in {"bool", "boolean"}:
        return sql.SQL("boolean")
    if normalized in {"date"}:
        return sql.SQL("date")
    if normalized in {"datetime", "timestamp", "timestamptz"}:
        return sql.SQL("timestamptz")
    return sql.SQL("text")


def _build_table(conn, resource_id: UUID, target_schema: str, target_table: str, geom_column: str | None) -> None:
    _assert_identifier(target_schema, "target_schema")
    _assert_identifier(target_table, "target_table")
    if geom_column:
        _assert_identifier(geom_column, "geom_column")

    fields = conn.execute(
        """
        SELECT field_name, data_type, is_geometry
        FROM app.dataset_fields
        WHERE resource_id = %s
        ORDER BY sort_order, field_name
        """,
        (resource_id,),
    ).fetchall()

    columns: list[sql.Composable] = [
        sql.SQL("id bigserial PRIMARY KEY"),
        sql.SQL("resource_id uuid NOT NULL DEFAULT {}").format(sql.Literal(resource_id)),
    ]
    seen = {"id", "resource_id"}
    geometry_column = geom_column

    for field in fields:
        column_name = _safe_identifier(field["field_name"], "field")
        if column_name in seen:
            continue
        seen.add(column_name)
        if field["is_geometry"] and not geometry_column:
            geometry_column = column_name
        columns.append(
            sql.SQL("{} {}").format(sql.Identifier(column_name), _pg_type(field["data_type"], field["is_geometry"]))
        )

    if geometry_column and geometry_column not in seen:
        columns.append(sql.SQL("{} geometry").format(sql.Identifier(geometry_column)))

    conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(target_schema)))
    conn.execute(
        sql.SQL("CREATE TABLE IF NOT EXISTS {}.{} ({})").format(
            sql.Identifier(target_schema),
            sql.Identifier(target_table),
            sql.SQL(", ").join(columns),
        )
    )
    if geometry_column:
        conn.execute(
            sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {}.{} USING GIST ({})").format(
                sql.Identifier(f"idx_{target_table}_{geometry_column}"),
                sql.Identifier(target_schema),
                sql.Identifier(target_table),
                sql.Identifier(geometry_column),
            )
        )


@router.get("/jobs", response_model=IngestJobListResponse)
def list_ingest_jobs(
    resource_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> IngestJobListResponse:
    clauses = []
    params: list[object] = []
    if resource_id:
        clauses.append(sql.SQL("resource_id = %s"))
        params.append(resource_id)
    if status_filter:
        clauses.append(sql.SQL("status = %s"))
        params.append(status_filter)
    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM app.ingest_jobs {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM app.ingest_jobs
                {}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()
    return IngestJobListResponse(items=[_to_job(dict(row)) for row in rows], total=total, limit=limit, offset=offset)


@router.post("/jobs", response_model=IngestJobRead, status_code=status.HTTP_201_CREATED)
def create_ingest_job(
    payload: IngestJobCreate,
    _current_user: UserRead = Depends(require_permission("data.ingest")),
) -> IngestJobRead:
    resource = _get_resource_or_404(payload.resource_id)
    target_table = payload.target_table or _safe_identifier(resource["resource_code"], "dataset")
    _assert_identifier(payload.target_schema, "target_schema")
    _assert_identifier(target_table, "target_table")

    try:
        with get_conn() as conn:
            task = conn.execute(
                """
                INSERT INTO ops.tasks (task_type, resource_id, status, progress, message, payload)
                VALUES ('ingest', %s, 'pending', 0, %s, %s)
                RETURNING *
                """,
                (
                    payload.resource_id,
                    "入库任务已创建",
                    json.dumps(
                        {
                            "target_schema": payload.target_schema,
                            "target_table": target_table,
                            "write_mode": payload.write_mode,
                        }
                    ),
                ),
            ).fetchone()
            row = conn.execute(
                """
                INSERT INTO app.ingest_jobs (
                    resource_id, task_id, target_schema, target_table, write_mode,
                    geom_column, srid, import_options, field_mapping
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    payload.resource_id,
                    task["id"],
                    payload.target_schema,
                    target_table,
                    payload.write_mode,
                    payload.geom_column,
                    payload.srid,
                    json.dumps(payload.import_options),
                    json.dumps(payload.field_mapping),
                ),
            ).fetchone()
    except (ForeignKeyViolation, CheckViolation) as exc:
        raise HTTPException(status_code=400, detail="Invalid ingest job settings") from exc
    return _to_job(dict(row))


@router.get("/jobs/{job_id}", response_model=IngestJobRead)
def get_ingest_job(job_id: UUID) -> IngestJobRead:
    return _get_job_or_404(job_id)


@router.patch("/jobs/{job_id}", response_model=IngestJobRead)
def update_ingest_job(
    job_id: UUID,
    payload: IngestJobUpdate,
    _current_user: UserRead = Depends(require_permission("data.ingest")),
) -> IngestJobRead:
    data = payload.model_dump(exclude_unset=True)
    if not data:
        return _get_job_or_404(job_id)

    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    if data.get("status") == "running":
        assignments.append(sql.SQL("started_at = COALESCE(started_at, now())"))
    if data.get("status") in {"success", "failed"}:
        assignments.append(sql.SQL("finished_at = COALESCE(finished_at, now())"))
    params = list(data.values())
    params.append(job_id)

    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL("UPDATE app.ingest_jobs SET {} WHERE id = %s RETURNING *").format(
                    sql.SQL(", ").join(assignments)
                ),
                params,
            ).fetchone()
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid ingest job update") from exc
    if not row:
        raise HTTPException(status_code=404, detail="Ingest job not found")
    return _to_job(dict(row))


@router.post("/resources/{resource_id}/run", response_model=IngestRunResponse)
def run_ingest(
    resource_id: UUID,
    payload: IngestJobCreate | None = None,
    _current_user: UserRead = Depends(require_permission("data.ingest")),
) -> IngestRunResponse:
    resource = _get_resource_or_404(resource_id)
    payload = payload or IngestJobCreate(resource_id=resource_id)
    if payload.resource_id != resource_id:
        raise HTTPException(status_code=400, detail="Payload resource_id must match path resource_id")

    target_table = payload.target_table or _safe_identifier(resource["resource_code"], "dataset")
    _assert_identifier(payload.target_schema, "target_schema")
    _assert_identifier(target_table, "target_table")

    try:
        with get_conn() as conn:
            task = conn.execute(
                """
                INSERT INTO ops.tasks (
                    task_type, resource_id, status, progress, message, payload,
                    started_at
                )
                VALUES ('ingest', %s, 'running', 10, %s, %s, now())
                RETURNING *
                """,
                (
                    resource_id,
                    "正在准备 PostGIS 入库表",
                    json.dumps({"target_schema": payload.target_schema, "target_table": target_table}),
                ),
            ).fetchone()
            job = conn.execute(
                """
                INSERT INTO app.ingest_jobs (
                    resource_id, task_id, target_schema, target_table, write_mode,
                    geom_column, srid, status, import_options, field_mapping, started_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'running', %s, %s, now())
                RETURNING *
                """,
                (
                    resource_id,
                    task["id"],
                    payload.target_schema,
                    target_table,
                    payload.write_mode,
                    payload.geom_column,
                    payload.srid,
                    json.dumps(payload.import_options),
                    json.dumps(payload.field_mapping),
                ),
            ).fetchone()

            _build_table(conn, resource_id, payload.target_schema, target_table, payload.geom_column)

            field_count = conn.execute(
                "SELECT count(*) AS count FROM app.dataset_fields WHERE resource_id = %s",
                (resource_id,),
            ).fetchone()["count"]
            row_count = 0
            conn.execute(
                """
                UPDATE app.ingest_jobs
                SET status = 'success',
                    row_count = %s,
                    success_count = %s,
                    failed_count = 0,
                    finished_at = now()
                WHERE id = %s
                """,
                (row_count, row_count, job["id"]),
            )
            conn.execute(
                """
                UPDATE ops.tasks
                SET status = 'success',
                    progress = 100,
                    message = %s,
                    result = %s,
                    finished_at = now()
                WHERE id = %s
                """,
                (
                    "PostGIS 入库表已准备完成",
                    json.dumps(
                        {
                            "target_schema": payload.target_schema,
                            "target_table": target_table,
                            "field_count": field_count,
                            "row_count": row_count,
                        }
                    ),
                    task["id"],
                ),
            )
            conn.execute(
                """
                UPDATE app.dataset_metadata
                SET table_schema = %s,
                    table_name = %s,
                    geom_column = COALESCE(%s, geom_column),
                    srid = COALESCE(%s, srid),
                    row_count = %s,
                    updated_at = now()
                WHERE resource_id = %s
                """,
                (payload.target_schema, target_table, payload.geom_column, payload.srid, row_count, resource_id),
            )
            conn.execute(
                """
                UPDATE app.data_resources
                SET lifecycle_status = CASE
                    WHEN lifecycle_status IN ('draft', 'uploaded', 'checked', 'annotated', 'ingest_failed') THEN 'ingested'
                    ELSE lifecycle_status
                END
                WHERE id = %s
                """,
                (resource_id,),
            )
            task = conn.execute("SELECT * FROM ops.tasks WHERE id = %s", (task["id"],)).fetchone()
            job = conn.execute("SELECT * FROM app.ingest_jobs WHERE id = %s", (job["id"],)).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Ingest job conflicts with existing data") from exc
    except (ForeignKeyViolation, CheckViolation) as exc:
        raise HTTPException(status_code=400, detail="Invalid ingest settings") from exc

    return IngestRunResponse(task=_to_task(dict(task)), job=_to_job(dict(job)))
