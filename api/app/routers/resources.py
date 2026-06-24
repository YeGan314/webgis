from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from psycopg import sql
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation

from app.config import get_settings
from app.db import get_conn
from app.schemas import (
    DatasetFieldCreate,
    DatasetFieldRead,
    DatasetFieldUpdate,
    DatasetMetadataRead,
    DatasetMetadataUpsert,
    ResourceCreate,
    ResourceFileRead,
    ResourceListResponse,
    ResourceRead,
    ResourceType,
    ResourceUpdate,
    TaskRead,
)

router = APIRouter(prefix="/resources", tags=["resources"])


def _resource_code() -> str:
    return f"RES-{uuid4().hex[:12].upper()}"


def _to_resource(row: dict) -> ResourceRead:
    return ResourceRead(**row)


def _to_file(row: dict) -> ResourceFileRead:
    if isinstance(row.get("parse_result"), str):
        row["parse_result"] = json.loads(row["parse_result"])
    return ResourceFileRead(**row)


def _to_field(row: dict) -> DatasetFieldRead:
    if isinstance(row.get("sample_values"), str):
        row["sample_values"] = json.loads(row["sample_values"])
    return DatasetFieldRead(**row)


def _to_task(row: dict) -> TaskRead:
    for key in ("payload", "result"):
        if isinstance(row.get(key), str):
            row[key] = json.loads(row[key])
    return TaskRead(**row)


def _safe_filename(filename: str) -> str:
    name = Path(filename).name
    return re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]", "_", name) or "upload.bin"


def _get_resource_or_404(resource_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM app.data_resources WHERE id = %s",
            (resource_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return row


@router.get("", response_model=ResourceListResponse)
def list_resources(
    resource_type: ResourceType | None = None,
    q: str | None = Query(default=None, min_length=1),
    lifecycle_status: str | None = None,
    publish_status: str | None = None,
    agent_enabled: bool | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ResourceListResponse:
    clauses: list[sql.Composable] = []
    params: list[object] = []

    if resource_type:
        clauses.append(sql.SQL("resource_type = %s"))
        params.append(resource_type)
    if lifecycle_status:
        clauses.append(sql.SQL("lifecycle_status = %s"))
        params.append(lifecycle_status)
    if publish_status:
        clauses.append(sql.SQL("publish_status = %s"))
        params.append(publish_status)
    if agent_enabled is not None:
        clauses.append(sql.SQL("agent_enabled = %s"))
        params.append(agent_enabled)
    if q:
        clauses.append(sql.SQL("(name ILIKE %s OR resource_code ILIKE %s OR summary ILIKE %s)"))
        like = f"%{q}%"
        params.extend([like, like, like])

    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM app.data_resources {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM app.data_resources
                {}
                ORDER BY updated_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()

    return ResourceListResponse(
        items=[_to_resource(dict(row)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ResourceRead, status_code=status.HTTP_201_CREATED)
def create_resource(payload: ResourceCreate) -> ResourceRead:
    resource_code = payload.resource_code or _resource_code()
    try:
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO app.data_resources (
                    resource_code, name, resource_type, summary, business_category,
                    keywords, source_org, permission_level, lifecycle_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    resource_code,
                    payload.name,
                    payload.resource_type,
                    payload.summary,
                    payload.business_category,
                    payload.keywords,
                    payload.source_org,
                    payload.permission_level,
                    payload.lifecycle_status,
                ),
            ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Resource code already exists") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid resource status or type") from exc

    return _to_resource(dict(row))


@router.get("/{resource_id}", response_model=ResourceRead)
def get_resource(resource_id: UUID) -> ResourceRead:
    return _to_resource(dict(_get_resource_or_404(resource_id)))


@router.patch("/{resource_id}", response_model=ResourceRead)
def update_resource(resource_id: UUID, payload: ResourceUpdate) -> ResourceRead:
    data = payload.model_dump(exclude_unset=True)
    if not data:
        return get_resource(resource_id)

    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    params = list(data.values())
    params.append(resource_id)

    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL("UPDATE app.data_resources SET {} WHERE id = %s RETURNING *").format(
                    sql.SQL(", ").join(assignments)
                ),
                params,
            ).fetchone()
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid resource update") from exc

    if not row:
        raise HTTPException(status_code=404, detail="Resource not found")
    return _to_resource(dict(row))


@router.post("/{resource_id}/files", response_model=ResourceFileRead, status_code=status.HTTP_201_CREATED)
async def upload_resource_file(
    resource_id: UUID,
    upload: UploadFile = File(...),
    is_primary: bool = True,
) -> ResourceFileRead:
    _get_resource_or_404(resource_id)

    root = get_settings().upload_root
    target_dir = root / str(resource_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _safe_filename(upload.filename or "upload.bin")
    target = target_dir / safe_name
    if target.exists():
        target = target_dir / f"{target.stem}-{uuid4().hex[:8]}{target.suffix}"

    digest = hashlib.sha256()
    size = 0
    with target.open("wb") as out:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
            out.write(chunk)

    file_type = target.suffix.lower().lstrip(".") or "unknown"
    storage_uri = str(target)

    with get_conn() as conn:
        if is_primary:
            conn.execute(
                "UPDATE app.resource_files SET is_primary = false WHERE resource_id = %s",
                (resource_id,),
            )
        row = conn.execute(
            """
            INSERT INTO app.resource_files (
                resource_id, original_name, storage_uri, file_type, mime_type,
                size_bytes, checksum, is_primary, parse_status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            RETURNING *
            """,
            (
                resource_id,
                upload.filename or safe_name,
                storage_uri,
                file_type,
                upload.content_type,
                size,
                digest.hexdigest(),
                is_primary,
            ),
        ).fetchone()
        conn.execute(
            """
            UPDATE app.data_resources
            SET lifecycle_status = CASE WHEN lifecycle_status = 'draft' THEN 'uploaded' ELSE lifecycle_status END
            WHERE id = %s
            """,
            (resource_id,),
        )

    return _to_file(dict(row))


@router.get("/{resource_id}/files", response_model=list[ResourceFileRead])
def list_resource_files(resource_id: UUID) -> list[ResourceFileRead]:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM app.resource_files
            WHERE resource_id = %s
            ORDER BY is_primary DESC, created_at DESC
            """,
            (resource_id,),
        ).fetchall()
    return [_to_file(dict(row)) for row in rows]


@router.post("/{resource_id}/files/{file_id}/parse", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_file_parse_task(resource_id: UUID, file_id: UUID) -> TaskRead:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        file_row = conn.execute(
            "SELECT * FROM app.resource_files WHERE id = %s AND resource_id = %s",
            (file_id, resource_id),
        ).fetchone()
        if not file_row:
            raise HTTPException(status_code=404, detail="Resource file not found")
        conn.execute(
            "UPDATE app.resource_files SET parse_status = 'pending' WHERE id = %s",
            (file_id,),
        )
        task = conn.execute(
            """
            INSERT INTO ops.tasks (task_type, resource_id, status, progress, message, payload)
            VALUES ('parse_file', %s, 'pending', 0, '文件解析任务已创建', %s)
            RETURNING *
            """,
            (
                resource_id,
                json.dumps({"file_id": str(file_id), "storage_uri": file_row["storage_uri"], "file_type": file_row["file_type"]}),
            ),
        ).fetchone()
    return _to_task(dict(task))


@router.put("/{resource_id}/metadata", response_model=DatasetMetadataRead)
def upsert_metadata(resource_id: UUID, payload: DatasetMetadataUpsert) -> DatasetMetadataRead:
    _get_resource_or_404(resource_id)
    bbox_sql = "NULL"
    bbox_params: list[object] = []
    if payload.bbox is not None:
        minx, miny, maxx, maxy = payload.bbox
        bbox_sql = "ST_MakeEnvelope(%s, %s, %s, %s, 4326)"
        bbox_params = [minx, miny, maxx, maxy]

    query = f"""
        WITH upsert AS (
        INSERT INTO app.dataset_metadata (
            resource_id, dataset_type, geometry_type, srid, bbox, time_start,
            time_end, update_frequency, table_schema, table_name, geom_column,
            row_count, file_count, storage_uri, metadata_completeness, extra_metadata
        )
        VALUES (%s, %s, %s, %s, {bbox_sql}, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (resource_id) DO UPDATE SET
            dataset_type = EXCLUDED.dataset_type,
            geometry_type = EXCLUDED.geometry_type,
            srid = EXCLUDED.srid,
            bbox = EXCLUDED.bbox,
            time_start = EXCLUDED.time_start,
            time_end = EXCLUDED.time_end,
            update_frequency = EXCLUDED.update_frequency,
            table_schema = EXCLUDED.table_schema,
            table_name = EXCLUDED.table_name,
            geom_column = EXCLUDED.geom_column,
            row_count = EXCLUDED.row_count,
            file_count = EXCLUDED.file_count,
            storage_uri = EXCLUDED.storage_uri,
            metadata_completeness = EXCLUDED.metadata_completeness,
            extra_metadata = EXCLUDED.extra_metadata
        RETURNING *
        )
        SELECT
            resource_id, dataset_type, geometry_type, srid,
            CASE
                WHEN bbox IS NULL THEN NULL
                ELSE ARRAY[ST_XMin(bbox), ST_YMin(bbox), ST_XMax(bbox), ST_YMax(bbox)]
            END AS bbox,
            ST_AsGeoJSON(bbox)::json AS bbox_geojson,
            time_start, time_end, update_frequency, table_schema, table_name,
            geom_column, row_count, file_count, storage_uri, metadata_completeness,
            extra_metadata, created_at, updated_at
        FROM upsert
    """
    params = [
        resource_id,
        payload.dataset_type,
        payload.geometry_type,
        payload.srid,
        *bbox_params,
        payload.time_start,
        payload.time_end,
        payload.update_frequency,
        payload.table_schema,
        payload.table_name,
        payload.geom_column,
        payload.row_count,
        payload.file_count,
        payload.storage_uri,
        payload.metadata_completeness,
        json.dumps(payload.extra_metadata),
    ]

    with get_conn() as conn:
        row = conn.execute(query, params).fetchone()
        conn.execute(
            """
            UPDATE app.data_resources
            SET lifecycle_status = CASE
                WHEN lifecycle_status IN ('draft', 'uploaded', 'checked') THEN 'annotated'
                ELSE lifecycle_status
            END
            WHERE id = %s
            """,
            (resource_id,),
        )

    return DatasetMetadataRead(**dict(row))


@router.get("/{resource_id}/metadata", response_model=DatasetMetadataRead)
def get_metadata(resource_id: UUID) -> DatasetMetadataRead:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                resource_id, dataset_type, geometry_type, srid,
                CASE
                    WHEN bbox IS NULL THEN NULL
                    ELSE ARRAY[ST_XMin(bbox), ST_YMin(bbox), ST_XMax(bbox), ST_YMax(bbox)]
                END AS bbox,
                ST_AsGeoJSON(bbox)::json AS bbox_geojson,
                time_start, time_end, update_frequency, table_schema, table_name,
                geom_column, row_count, file_count, storage_uri, metadata_completeness,
                extra_metadata, created_at, updated_at
            FROM app.dataset_metadata
            WHERE resource_id = %s
            """,
            (resource_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Metadata not found")
    return DatasetMetadataRead(**dict(row))


@router.post("/{resource_id}/fields", response_model=DatasetFieldRead, status_code=status.HTTP_201_CREATED)
def create_field(resource_id: UUID, payload: DatasetFieldCreate) -> DatasetFieldRead:
    _get_resource_or_404(resource_id)
    try:
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO app.dataset_fields (
                    resource_id, field_name, alias_name, data_type, business_meaning,
                    unit, sample_values, enum_group, is_geometry, is_time, is_display,
                    is_queryable, is_filterable, is_statistical, is_groupable,
                    is_sortable, allow_agent, sensitivity_level, sort_order
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    resource_id,
                    payload.field_name,
                    payload.alias_name,
                    payload.data_type,
                    payload.business_meaning,
                    payload.unit,
                    json.dumps(payload.sample_values),
                    payload.enum_group,
                    payload.is_geometry,
                    payload.is_time,
                    payload.is_display,
                    payload.is_queryable,
                    payload.is_filterable,
                    payload.is_statistical,
                    payload.is_groupable,
                    payload.is_sortable,
                    payload.allow_agent,
                    payload.sensitivity_level,
                    payload.sort_order,
                ),
            ).fetchone()
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Field already exists for this resource") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid field settings") from exc
    return _to_field(dict(row))


@router.get("/{resource_id}/fields", response_model=list[DatasetFieldRead])
def list_fields(resource_id: UUID) -> list[DatasetFieldRead]:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM app.dataset_fields
            WHERE resource_id = %s
            ORDER BY sort_order, field_name
            """,
            (resource_id,),
        ).fetchall()
    return [_to_field(dict(row)) for row in rows]


@router.patch("/{resource_id}/fields/{field_id}", response_model=DatasetFieldRead)
def update_field(resource_id: UUID, field_id: UUID, payload: DatasetFieldUpdate) -> DatasetFieldRead:
    _get_resource_or_404(resource_id)
    data = payload.model_dump(exclude_unset=True)
    if "sample_values" in data:
        data["sample_values"] = json.dumps(data["sample_values"])
    if not data:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM app.dataset_fields WHERE id = %s AND resource_id = %s",
                (field_id, resource_id),
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Field not found")
        return _to_field(dict(row))

    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    params = list(data.values())
    params.extend([field_id, resource_id])
    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL(
                    "UPDATE app.dataset_fields SET {} WHERE id = %s AND resource_id = %s RETURNING *"
                ).format(sql.SQL(", ").join(assignments)),
                params,
            ).fetchone()
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid field settings") from exc
    if not row:
        raise HTTPException(status_code=404, detail="Field not found")
    return _to_field(dict(row))


@router.delete("/{resource_id}/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(resource_id: UUID, field_id: UUID) -> None:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        row = conn.execute(
            "DELETE FROM app.dataset_fields WHERE id = %s AND resource_id = %s RETURNING id",
            (field_id, resource_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Field not found")
