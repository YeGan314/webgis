from __future__ import annotations

import json
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import sql
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation

from app.config import get_settings
from app.db import get_conn
from app.schemas import (
    LayerStyleCreate,
    LayerStyleRead,
    ServiceEndpointCreate,
    ServiceEndpointListResponse,
    ServiceEndpointRead,
    ServiceEndpointUpdate,
    UserRead,
)
from app.security import require_permission

router = APIRouter(tags=["services"])


def _load_json(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _safe_name(value: str, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]", "_", value.strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text or text[0].isdigit():
        text = fallback
    return text[:80]


def _to_service(row: dict) -> ServiceEndpointRead:
    row["config"] = _load_json(row.get("config")) or {}
    return ServiceEndpointRead(**row)


def _to_style(row: dict) -> LayerStyleRead:
    row["config"] = _load_json(row.get("config")) or {}
    return LayerStyleRead(**row)


def _get_resource_or_404(resource_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.data_resources WHERE id = %s", (resource_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return row


def _get_metadata(resource_id: UUID) -> dict | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM app.dataset_metadata WHERE resource_id = %s",
            (resource_id,),
        ).fetchone()


def _build_urls(service_type: str, workspace: str | None, layer_name: str, metadata: dict | None) -> dict[str, str | None]:
    settings = get_settings()
    workspace = workspace or "webgis"
    qualified_layer = f"{workspace}:{layer_name}"

    if service_type == "geoserver_wms":
        base = f"{settings.geoserver_public_url}/{workspace}/wms"
        return {
            "endpoint_url": f"{base}?service=WMS&version=1.1.0&request=GetMap&layers={qualified_layer}",
            "capabilities_url": f"{base}?service=WMS&request=GetCapabilities",
            "internal_url": base,
        }
    if service_type == "geoserver_wfs":
        base = f"{settings.geoserver_public_url}/{workspace}/wfs"
        return {
            "endpoint_url": f"{base}?service=WFS&version=1.0.0&request=GetFeature&typeName={qualified_layer}",
            "capabilities_url": f"{base}?service=WFS&request=GetCapabilities",
            "internal_url": base,
        }
    if service_type == "martin_mvt":
        source = layer_name
        if metadata and metadata.get("table_schema") and metadata.get("table_name"):
            source = f"{metadata['table_schema']}.{metadata['table_name']}"
        return {
            "endpoint_url": f"{settings.martin_public_url}/{source}/{{z}}/{{x}}/{{y}}.pbf",
            "capabilities_url": f"{settings.martin_public_url}/catalog",
            "internal_url": f"{settings.martin_public_url}/{source}",
        }
    return {"endpoint_url": None, "capabilities_url": None, "internal_url": None}


@router.get("/services", response_model=ServiceEndpointListResponse)
def list_services(
    resource_id: UUID | None = None,
    service_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ServiceEndpointListResponse:
    clauses = []
    params: list[object] = []
    if resource_id:
        clauses.append(sql.SQL("resource_id = %s"))
        params.append(resource_id)
    if service_type:
        clauses.append(sql.SQL("service_type = %s"))
        params.append(service_type)
    if status_filter:
        clauses.append(sql.SQL("status = %s"))
        params.append(status_filter)
    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM app.service_endpoints {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM app.service_endpoints
                {}
                ORDER BY updated_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()
    return ServiceEndpointListResponse(
        items=[_to_service(dict(row)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/resources/{resource_id}/services", response_model=list[ServiceEndpointRead])
def list_resource_services(resource_id: UUID) -> list[ServiceEndpointRead]:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM app.service_endpoints
            WHERE resource_id = %s
            ORDER BY service_type, layer_name
            """,
            (resource_id,),
        ).fetchall()
    return [_to_service(dict(row)) for row in rows]


@router.post("/services", response_model=ServiceEndpointRead, status_code=status.HTTP_201_CREATED)
def create_service(
    payload: ServiceEndpointCreate,
    _current_user: UserRead = Depends(require_permission("service.publish")),
) -> ServiceEndpointRead:
    resource = _get_resource_or_404(payload.resource_id)
    metadata = _get_metadata(payload.resource_id)
    layer_name = payload.layer_name or _safe_name(resource["resource_code"], "layer")
    service_name = payload.service_name or f"{resource['name']} {payload.service_type}"
    urls = _build_urls(payload.service_type, payload.workspace, layer_name, metadata)

    try:
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO app.service_endpoints (
                    resource_id, service_type, service_name, workspace, datastore, layer_name,
                    endpoint_url, internal_url, capabilities_url, config, status, published_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s = 'published' THEN now() ELSE NULL END)
                RETURNING *
                """,
                (
                    payload.resource_id,
                    payload.service_type,
                    service_name,
                    payload.workspace,
                    payload.datastore,
                    layer_name,
                    payload.endpoint_url or urls["endpoint_url"],
                    payload.internal_url or urls["internal_url"],
                    payload.capabilities_url or urls["capabilities_url"],
                    json.dumps(payload.config),
                    payload.status,
                    payload.status,
                ),
            ).fetchone()
            conn.execute(
                """
                UPDATE app.data_resources
                SET publish_status = CASE WHEN %s = 'published' THEN 'published' ELSE publish_status END,
                    lifecycle_status = CASE
                        WHEN %s = 'published' AND lifecycle_status IN ('ingested', 'publish_failed') THEN 'published'
                        ELSE lifecycle_status
                    END
                WHERE id = %s
                """,
                (payload.status, payload.status, payload.resource_id),
            )
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Service endpoint already exists") from exc
    except (ForeignKeyViolation, CheckViolation) as exc:
        raise HTTPException(status_code=400, detail="Invalid service endpoint settings") from exc
    return _to_service(dict(row))


@router.get("/services/{service_id}", response_model=ServiceEndpointRead)
def get_service(service_id: UUID) -> ServiceEndpointRead:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.service_endpoints WHERE id = %s", (service_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Service endpoint not found")
    return _to_service(dict(row))


@router.patch("/services/{service_id}", response_model=ServiceEndpointRead)
def update_service(
    service_id: UUID,
    payload: ServiceEndpointUpdate,
    _current_user: UserRead = Depends(require_permission("service.publish")),
) -> ServiceEndpointRead:
    data = payload.model_dump(exclude_unset=True)
    if "config" in data:
        data["config"] = json.dumps(data["config"])
    if not data:
        return get_service(service_id)

    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    if data.get("status") == "published":
        assignments.append(sql.SQL("published_at = COALESCE(published_at, now())"))
    params = list(data.values())
    params.append(service_id)

    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL("UPDATE app.service_endpoints SET {} WHERE id = %s RETURNING *").format(
                    sql.SQL(", ").join(assignments)
                ),
                params,
            ).fetchone()
            if row and data.get("status"):
                conn.execute(
                    """
                    UPDATE app.data_resources
                    SET publish_status = CASE
                        WHEN %s = 'published' THEN 'published'
                        WHEN %s = 'failed' THEN 'failed'
                        WHEN %s = 'offline' THEN 'offline'
                        ELSE publish_status
                    END
                    WHERE id = %s
                    """,
                    (data["status"], data["status"], data["status"], row["resource_id"]),
                )
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid service endpoint update") from exc
    if not row:
        raise HTTPException(status_code=404, detail="Service endpoint not found")
    return _to_service(dict(row))


@router.post("/resources/{resource_id}/publish", response_model=list[ServiceEndpointRead])
def publish_resource(
    resource_id: UUID,
    service_types: list[str] = Query(default=["geoserver_wms", "geoserver_wfs", "martin_mvt"]),
    _current_user: UserRead = Depends(require_permission("service.publish")),
) -> list[ServiceEndpointRead]:
    resource = _get_resource_or_404(resource_id)
    metadata = _get_metadata(resource_id)
    if not metadata or not metadata.get("table_schema") or not metadata.get("table_name"):
        raise HTTPException(status_code=400, detail="Resource must be ingested before publishing")

    layer_name = _safe_name(metadata["table_name"], "layer")
    created: list[ServiceEndpointRead] = []
    with get_conn() as conn:
        for service_type in service_types:
            urls = _build_urls(service_type, "webgis", layer_name, metadata)
            try:
                row = conn.execute(
                    """
                    INSERT INTO app.service_endpoints (
                        resource_id, service_type, service_name, workspace, datastore,
                        layer_name, endpoint_url, internal_url, capabilities_url,
                        config, status, published_at
                    )
                    VALUES (%s, %s, %s, 'webgis', 'postgis', %s, %s, %s, %s, %s, 'published', now())
                    ON CONFLICT (resource_id, service_type, layer_name) DO UPDATE SET
                        endpoint_url = EXCLUDED.endpoint_url,
                        internal_url = EXCLUDED.internal_url,
                        capabilities_url = EXCLUDED.capabilities_url,
                        config = EXCLUDED.config,
                        status = 'published',
                        error_message = NULL,
                        published_at = COALESCE(app.service_endpoints.published_at, now())
                    RETURNING *
                    """,
                    (
                        resource_id,
                        service_type,
                        f"{resource['name']} {service_type}",
                        layer_name,
                        urls["endpoint_url"],
                        urls["internal_url"],
                        urls["capabilities_url"],
                        json.dumps({"source": f"{metadata['table_schema']}.{metadata['table_name']}"}),
                    ),
                ).fetchone()
            except CheckViolation as exc:
                raise HTTPException(status_code=400, detail=f"Unsupported service type: {service_type}") from exc
            created.append(_to_service(dict(row)))

        conn.execute(
            """
            UPDATE app.data_resources
            SET publish_status = 'published',
                lifecycle_status = CASE
                    WHEN lifecycle_status IN ('ingested', 'publish_failed') THEN 'published'
                    ELSE lifecycle_status
                END
            WHERE id = %s
            """,
            (resource_id,),
        )
    return created


@router.post("/resources/{resource_id}/offline", response_model=list[ServiceEndpointRead])
def offline_resource(
    resource_id: UUID,
    _current_user: UserRead = Depends(require_permission("service.offline")),
) -> list[ServiceEndpointRead]:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            UPDATE app.service_endpoints
            SET status = 'offline'
            WHERE resource_id = %s
            RETURNING *
            """,
            (resource_id,),
        ).fetchall()
        conn.execute(
            "UPDATE app.data_resources SET publish_status = 'offline', lifecycle_status = 'offline' WHERE id = %s",
            (resource_id,),
        )
    return [_to_service(dict(row)) for row in rows]


@router.post("/styles", response_model=LayerStyleRead, status_code=status.HTTP_201_CREATED)
def create_style(
    payload: LayerStyleCreate,
    _current_user: UserRead = Depends(require_permission("service.publish")),
) -> LayerStyleRead:
    _get_resource_or_404(payload.resource_id)
    try:
        with get_conn() as conn:
            if payload.is_default:
                conn.execute("UPDATE app.layer_styles SET is_default = false WHERE resource_id = %s", (payload.resource_id,))
            row = conn.execute(
                """
                INSERT INTO app.layer_styles (resource_id, name, style_type, config, sld_body, is_default)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    payload.resource_id,
                    payload.name,
                    payload.style_type,
                    json.dumps(payload.config),
                    payload.sld_body,
                    payload.is_default,
                ),
            ).fetchone()
    except (ForeignKeyViolation, CheckViolation, UniqueViolation) as exc:
        raise HTTPException(status_code=400, detail="Invalid style settings") from exc
    return _to_style(dict(row))


@router.get("/resources/{resource_id}/styles", response_model=list[LayerStyleRead])
def list_resource_styles(resource_id: UUID) -> list[LayerStyleRead]:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM app.layer_styles
            WHERE resource_id = %s
            ORDER BY is_default DESC, updated_at DESC
            """,
            (resource_id,),
        ).fetchall()
    return [_to_style(dict(row)) for row in rows]
