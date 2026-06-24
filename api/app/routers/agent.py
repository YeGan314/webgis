from __future__ import annotations

import json
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import sql

from app.db import get_conn
from app.schemas import (
    AgentCallLogRead,
    AgentCatalogResponse,
    AgentCountResponse,
    AgentGroupByResponse,
    AgentLayerConfig,
    AgentToolRead,
    DatasetAgentToolRead,
    DatasetAgentToolSet,
    DatasetFieldRead,
    DatasetMetadataRead,
    ResourceRead,
    ServiceEndpointRead,
    UserRead,
)
from app.security import require_permission

router = APIRouter(prefix="/agent", tags=["agent"])


def _load_json(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _to_resource(row: dict) -> ResourceRead:
    return ResourceRead(**row)


def _to_tool(row: dict) -> AgentToolRead:
    row["input_schema"] = _load_json(row.get("input_schema")) or {}
    row["output_schema"] = _load_json(row.get("output_schema")) or {}
    return AgentToolRead(**row)


def _to_dataset_tool(row: dict) -> DatasetAgentToolRead:
    row["config"] = _load_json(row.get("config")) or {}
    return DatasetAgentToolRead(**row)


def _to_field(row: dict) -> DatasetFieldRead:
    row["sample_values"] = _load_json(row.get("sample_values")) or []
    return DatasetFieldRead(**row)


def _to_service(row: dict) -> ServiceEndpointRead:
    row["config"] = _load_json(row.get("config")) or {}
    return ServiceEndpointRead(**row)


def _to_log(row: dict) -> AgentCallLogRead:
    row["input"] = _load_json(row.get("input")) or {}
    row["output_summary"] = _load_json(row.get("output_summary")) or {}
    return AgentCallLogRead(**row)


def _metadata_from_row(row: dict | None) -> DatasetMetadataRead | None:
    if not row:
        return None
    return DatasetMetadataRead(**row)


def _agent_resource(resource_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM app.data_resources WHERE id = %s AND agent_enabled = true",
            (resource_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent-enabled resource not found")
    return row


def _agent_field(conn, resource_id: UUID, field_name: str) -> dict:
    row = conn.execute(
        """
        SELECT *
        FROM app.dataset_fields
        WHERE resource_id = %s
          AND field_name = %s
          AND allow_agent = true
          AND sensitivity_level NOT IN ('sensitive', 'blocked')
        """,
        (resource_id, field_name),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="Field is not available for Agent")
    return row


def _agent_metadata(conn, resource_id: UUID) -> dict:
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
        raise HTTPException(status_code=400, detail="Resource metadata is missing")
    return row


def _write_log(
    conn,
    resource_id: UUID | None,
    tool_code: str,
    input_payload: dict,
    output_summary: dict,
    status_text: str,
    started: float,
) -> None:
    duration_ms = int((time.perf_counter() - started) * 1000)
    conn.execute(
        """
        INSERT INTO app.agent_call_logs (
            resource_id, tool_code, input, output_summary, status, duration_ms
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            resource_id,
            tool_code,
            json.dumps(input_payload),
            json.dumps(output_summary),
            status_text,
            duration_ms,
        ),
    )


@router.get("/tools", response_model=list[AgentToolRead])
def list_agent_tools(enabled: bool | None = True) -> list[AgentToolRead]:
    query = "SELECT * FROM app.agent_tools"
    params: list[object] = []
    if enabled is not None:
        query += " WHERE enabled = %s"
        params.append(enabled)
    query += " ORDER BY code"
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [_to_tool(dict(row)) for row in rows]


@router.post("/resources/{resource_id}/tools", response_model=list[DatasetAgentToolRead])
def set_resource_agent_tools(
    resource_id: UUID,
    payload: DatasetAgentToolSet,
    _current_user: UserRead = Depends(require_permission("agent.enable_dataset")),
) -> list[DatasetAgentToolRead]:
    with get_conn() as conn:
        resource = conn.execute("SELECT * FROM app.data_resources WHERE id = %s", (resource_id,)).fetchone()
        if not resource:
            raise HTTPException(status_code=404, detail="Resource not found")

        tools = conn.execute(
            "SELECT * FROM app.agent_tools WHERE code = ANY(%s) AND enabled = true",
            (payload.tool_codes,),
        ).fetchall()
        found_codes = {tool["code"] for tool in tools}
        missing = set(payload.tool_codes) - found_codes
        if missing:
            raise HTTPException(status_code=400, detail=f"Unknown or disabled tools: {sorted(missing)}")

        conn.execute("DELETE FROM app.dataset_agent_tools WHERE resource_id = %s", (resource_id,))
        for tool in tools:
            conn.execute(
                """
                INSERT INTO app.dataset_agent_tools (resource_id, tool_id, enabled, config)
                VALUES (%s, %s, %s, %s)
                """,
                (resource_id, tool["id"], payload.enabled, json.dumps(payload.config)),
            )

        conn.execute(
            "UPDATE app.data_resources SET agent_enabled = %s WHERE id = %s",
            (bool(tools) and payload.enabled, resource_id),
        )
        rows = conn.execute(
            """
            SELECT dat.resource_id, dat.tool_id, at.code AS tool_code, at.name AS tool_name,
                   dat.enabled, dat.config, dat.created_at
            FROM app.dataset_agent_tools dat
            JOIN app.agent_tools at ON at.id = dat.tool_id
            WHERE dat.resource_id = %s
            ORDER BY at.code
            """,
            (resource_id,),
        ).fetchall()
    return [_to_dataset_tool(dict(row)) for row in rows]


@router.post("/resources/{resource_id}/enable", response_model=ResourceRead)
def enable_agent_resource(
    resource_id: UUID,
    _current_user: UserRead = Depends(require_permission("agent.enable_dataset")),
) -> ResourceRead:
    with get_conn() as conn:
        allowed_fields = conn.execute(
            """
            SELECT count(*) AS count
            FROM app.dataset_fields
            WHERE resource_id = %s
              AND allow_agent = true
              AND sensitivity_level NOT IN ('sensitive', 'blocked')
            """,
            (resource_id,),
        ).fetchone()["count"]
        enabled_tools = conn.execute(
            """
            SELECT count(*) AS count
            FROM app.dataset_agent_tools
            WHERE resource_id = %s AND enabled = true
            """,
            (resource_id,),
        ).fetchone()["count"]
        if allowed_fields == 0:
            raise HTTPException(status_code=400, detail="No Agent-allowed fields configured")
        if enabled_tools == 0:
            raise HTTPException(status_code=400, detail="No Agent tools configured")
        row = conn.execute(
            """
            UPDATE app.data_resources
            SET agent_enabled = true,
                lifecycle_status = CASE
                    WHEN lifecycle_status IN ('published', 'agent_enabled') THEN 'agent_enabled'
                    ELSE lifecycle_status
                END
            WHERE id = %s
            RETURNING *
            """,
            (resource_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Resource not found")
    return _to_resource(dict(row))


@router.get("/catalog", response_model=AgentCatalogResponse)
def search_agent_catalog(
    q: str | None = Query(default=None, min_length=1),
    resource_type: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AgentCatalogResponse:
    clauses = [sql.SQL("agent_enabled = true")]
    params: list[object] = []
    if q:
        clauses.append(sql.SQL("(name ILIKE %s OR resource_code ILIKE %s OR summary ILIKE %s)"))
        like = f"%{q}%"
        params.extend([like, like, like])
    if resource_type:
        clauses.append(sql.SQL("resource_type = %s"))
        params.append(resource_type)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    started = time.perf_counter()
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
        _write_log(
            conn,
            None,
            "search_data_catalog",
            {"q": q, "resource_type": resource_type},
            {"total": total},
            "success",
            started,
        )
    return AgentCatalogResponse(items=[_to_resource(dict(row)) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/resources/{resource_id}/metadata", response_model=DatasetMetadataRead)
def get_agent_metadata(resource_id: UUID) -> DatasetMetadataRead:
    _agent_resource(resource_id)
    started = time.perf_counter()
    with get_conn() as conn:
        row = _agent_metadata(conn, resource_id)
        _write_log(conn, resource_id, "get_dataset_metadata", {}, {"has_metadata": True}, "success", started)
    return DatasetMetadataRead(**dict(row))


@router.get("/resources/{resource_id}/fields", response_model=list[DatasetFieldRead])
def get_agent_fields(resource_id: UUID) -> list[DatasetFieldRead]:
    _agent_resource(resource_id)
    started = time.perf_counter()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM app.dataset_fields
            WHERE resource_id = %s
              AND allow_agent = true
              AND sensitivity_level NOT IN ('sensitive', 'blocked')
            ORDER BY sort_order, field_name
            """,
            (resource_id,),
        ).fetchall()
        _write_log(conn, resource_id, "get_field_dictionary", {}, {"field_count": len(rows)}, "success", started)
    return [_to_field(dict(row)) for row in rows]


@router.get("/resources/{resource_id}/layer-config", response_model=AgentLayerConfig)
def build_agent_layer(resource_id: UUID) -> AgentLayerConfig:
    resource = _agent_resource(resource_id)
    started = time.perf_counter()
    with get_conn() as conn:
        metadata = _agent_metadata(conn, resource_id)
        services = conn.execute(
            """
            SELECT *
            FROM app.service_endpoints
            WHERE resource_id = %s AND status = 'published'
            ORDER BY service_type
            """,
            (resource_id,),
        ).fetchall()
        _write_log(
            conn,
            resource_id,
            "build_map_layer",
            {},
            {"service_count": len(services)},
            "success",
            started,
        )
    return AgentLayerConfig(
        resource=_to_resource(dict(resource)),
        metadata=_metadata_from_row(dict(metadata)),
        services=[_to_service(dict(row)) for row in services],
    )


@router.get("/resources/{resource_id}/count", response_model=AgentCountResponse)
def query_agent_count(resource_id: UUID) -> AgentCountResponse:
    _agent_resource(resource_id)
    started = time.perf_counter()
    with get_conn() as conn:
        metadata = _agent_metadata(conn, resource_id)
        count = 0
        if metadata.get("table_schema") and metadata.get("table_name"):
            count = conn.execute(
                sql.SQL("SELECT count(*) AS count FROM {}.{}").format(
                    sql.Identifier(metadata["table_schema"]),
                    sql.Identifier(metadata["table_name"]),
                )
            ).fetchone()["count"]
        _write_log(conn, resource_id, "query_dataset_count", {}, {"count": count}, "success", started)
    return AgentCountResponse(
        resource_id=resource_id,
        table_schema=metadata.get("table_schema"),
        table_name=metadata.get("table_name"),
        count=count,
    )


@router.get("/resources/{resource_id}/group-by/{field_name}", response_model=AgentGroupByResponse)
def group_agent_field(
    resource_id: UUID,
    field_name: str,
    limit: int = Query(default=20, ge=1, le=100),
) -> AgentGroupByResponse:
    _agent_resource(resource_id)
    started = time.perf_counter()
    with get_conn() as conn:
        metadata = _agent_metadata(conn, resource_id)
        field = _agent_field(conn, resource_id, field_name)
        if not metadata.get("table_schema") or not metadata.get("table_name"):
            raise HTTPException(status_code=400, detail="Resource is not linked to a database table")
        rows = conn.execute(
            sql.SQL(
                """
                SELECT {}::text AS value, count(*) AS count
                FROM {}.{}
                GROUP BY {}
                ORDER BY count DESC
                LIMIT %s
                """
            ).format(
                sql.Identifier(field["field_name"]),
                sql.Identifier(metadata["table_schema"]),
                sql.Identifier(metadata["table_name"]),
                sql.Identifier(field["field_name"]),
            ),
            (limit,),
        ).fetchall()
        items = [{"value": row["value"], "count": row["count"]} for row in rows]
        _write_log(
            conn,
            resource_id,
            "group_by_field",
            {"field_name": field_name, "limit": limit},
            {"item_count": len(items)},
            "success",
            started,
        )
    return AgentGroupByResponse(resource_id=resource_id, field_name=field_name, items=items)


@router.get("/logs", response_model=list[AgentCallLogRead])
def list_agent_logs(
    resource_id: UUID | None = None,
    tool_code: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AgentCallLogRead]:
    clauses = []
    params: list[object] = []
    if resource_id:
        clauses.append(sql.SQL("resource_id = %s"))
        params.append(resource_id)
    if tool_code:
        clauses.append(sql.SQL("tool_code = %s"))
        params.append(tool_code)
    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)
    with get_conn() as conn:
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM app.agent_call_logs
                {}
                ORDER BY created_at DESC
                LIMIT %s
                """
            ).format(where_sql),
            [*params, limit],
        ).fetchall()
    return [_to_log(dict(row)) for row in rows]
