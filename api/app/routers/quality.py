from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from psycopg.errors import CheckViolation, ForeignKeyViolation

from app.db import get_conn
from app.schemas import (
    QualityCheckCreate,
    QualityCheckItemCreate,
    QualityCheckItemRead,
    QualityCheckListResponse,
    QualityCheckRead,
    QualityRunResponse,
    TaskRead,
)

router = APIRouter(tags=["quality"])


def _load_json(value: object) -> object:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _to_item(row: dict) -> QualityCheckItemRead:
    row["detail"] = _load_json(row.get("detail")) or {}
    return QualityCheckItemRead(**row)


def _to_check(row: dict, items: list[QualityCheckItemRead]) -> QualityCheckRead:
    return QualityCheckRead(**row, items=items)


def _to_task(row: dict) -> TaskRead:
    row["payload"] = _load_json(row.get("payload")) or {}
    row["result"] = _load_json(row.get("result")) or {}
    return TaskRead(**row)


def _get_resource_or_404(resource_id: UUID) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM app.data_resources WHERE id = %s",
            (resource_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return row


def _get_check_or_404(check_id: UUID) -> QualityCheckRead:
    with get_conn() as conn:
        check = conn.execute(
            "SELECT * FROM app.quality_checks WHERE id = %s",
            (check_id,),
        ).fetchone()
        if not check:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quality check not found")
        item_rows = conn.execute(
            """
            SELECT *
            FROM app.quality_check_items
            WHERE check_id = %s
            ORDER BY
                CASE severity WHEN 'block' THEN 1 WHEN 'warn' THEN 2 ELSE 3 END,
                created_at
            """,
            (check_id,),
        ).fetchall()
    return _to_check(dict(check), [_to_item(dict(row)) for row in item_rows])


def _status_from_items(items: list[QualityCheckItemCreate]) -> str:
    severities = {item.severity for item in items}
    if "block" in severities:
        return "block"
    if "warn" in severities:
        return "warn"
    return "pass"


def _score_from_items(items: list[QualityCheckItemCreate]) -> float:
    penalties = {"block": 40, "warn": 15, "suggest": 5}
    score = 100 - sum(penalties[item.severity] for item in items)
    return float(max(0, score))


def _insert_check(conn, payload: QualityCheckCreate) -> QualityCheckRead:
    check = conn.execute(
        """
        INSERT INTO app.quality_checks (resource_id, task_id, overall_status, score)
        VALUES (%s, %s, %s, %s)
        RETURNING *
        """,
        (payload.resource_id, payload.task_id, payload.overall_status, payload.score),
    ).fetchone()

    items: list[QualityCheckItemRead] = []
    for item in payload.items:
        item_row = conn.execute(
            """
            INSERT INTO app.quality_check_items (
                check_id, severity, item_code, message, detail, fixed
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                check["id"],
                item.severity,
                item.item_code,
                item.message,
                json.dumps(item.detail),
                item.fixed,
            ),
        ).fetchone()
        items.append(_to_item(dict(item_row)))

    next_lifecycle = "check_failed" if payload.overall_status == "block" else "checked"
    conn.execute(
        """
        UPDATE app.data_resources
        SET quality_status = %s,
            lifecycle_status = CASE
                WHEN lifecycle_status IN ('draft', 'uploaded', 'check_failed') THEN %s
                ELSE lifecycle_status
            END
        WHERE id = %s
        """,
        (payload.overall_status, next_lifecycle, payload.resource_id),
    )
    return _to_check(dict(check), items)


@router.get("/resources/{resource_id}/quality-checks", response_model=QualityCheckListResponse)
def list_resource_quality_checks(
    resource_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> QualityCheckListResponse:
    _get_resource_or_404(resource_id)
    with get_conn() as conn:
        total = conn.execute(
            "SELECT count(*) AS count FROM app.quality_checks WHERE resource_id = %s",
            (resource_id,),
        ).fetchone()["count"]
        rows = conn.execute(
            """
            SELECT *
            FROM app.quality_checks
            WHERE resource_id = %s
            ORDER BY checked_at DESC
            LIMIT %s OFFSET %s
            """,
            (resource_id, limit, offset),
        ).fetchall()

    items = [_get_check_or_404(row["id"]) for row in rows]
    return QualityCheckListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/quality-checks", response_model=QualityCheckRead, status_code=status.HTTP_201_CREATED)
def create_quality_check(payload: QualityCheckCreate) -> QualityCheckRead:
    try:
        with get_conn() as conn:
            return _insert_check(conn, payload)
    except ForeignKeyViolation as exc:
        raise HTTPException(status_code=404, detail="Related resource or task not found") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid quality check settings") from exc


@router.get("/quality-checks/{check_id}", response_model=QualityCheckRead)
def get_quality_check(check_id: UUID) -> QualityCheckRead:
    return _get_check_or_404(check_id)


@router.post("/resources/{resource_id}/quality-checks/run", response_model=QualityRunResponse)
def run_basic_quality_check(resource_id: UUID) -> QualityRunResponse:
    _get_resource_or_404(resource_id)

    with get_conn() as conn:
        file_stats = conn.execute(
            """
            SELECT count(*) AS file_count,
                   count(*) FILTER (WHERE is_primary) AS primary_count
            FROM app.resource_files
            WHERE resource_id = %s
            """,
            (resource_id,),
        ).fetchone()
        metadata_exists = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM app.dataset_metadata WHERE resource_id = %s) AS exists",
            (resource_id,),
        ).fetchone()["exists"]
        field_count = conn.execute(
            "SELECT count(*) AS count FROM app.dataset_fields WHERE resource_id = %s",
            (resource_id,),
        ).fetchone()["count"]

        items: list[QualityCheckItemCreate] = []
        if file_stats["file_count"] == 0:
            items.append(
                QualityCheckItemCreate(
                    severity="block",
                    item_code="missing_file",
                    message="资源还没有上传文件，无法进入入库或发布流程。",
                )
            )
        elif file_stats["primary_count"] == 0:
            items.append(
                QualityCheckItemCreate(
                    severity="warn",
                    item_code="missing_primary_file",
                    message="资源已有文件，但没有设置主文件，后续解析时可能无法自动识别入口文件。",
                )
            )

        if not metadata_exists:
            items.append(
                QualityCheckItemCreate(
                    severity="warn",
                    item_code="missing_metadata",
                    message="资源还没有填写数据集元数据，建议补充坐标系、范围、表名等信息。",
                )
            )

        if field_count == 0:
            items.append(
                QualityCheckItemCreate(
                    severity="suggest",
                    item_code="missing_fields",
                    message="资源还没有字段字典，后续 Agent 查询、统计和解释能力会受限。",
                )
            )

        overall_status = _status_from_items(items)
        score = _score_from_items(items)
        result = {
            "overall_status": overall_status,
            "score": score,
            "item_count": len(items),
        }

        task_row = conn.execute(
            """
            INSERT INTO ops.tasks (
                task_type, resource_id, status, progress, message, payload, result,
                started_at, finished_at
            )
            VALUES (
                'quality_check', %s, 'success', 100, %s, %s, %s, now(), now()
            )
            RETURNING *
            """,
            (
                resource_id,
                "基础质量检查完成",
                json.dumps({"resource_id": str(resource_id), "mode": "basic"}),
                json.dumps(result),
            ),
        ).fetchone()

        check = _insert_check(
            conn,
            QualityCheckCreate(
                resource_id=resource_id,
                task_id=task_row["id"],
                overall_status=overall_status,
                score=score,
                items=items,
            ),
        )

    return QualityRunResponse(task=_to_task(dict(task_row)), check=check)
