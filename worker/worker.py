from __future__ import annotations

import json
import os
import re
import time
import csv
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://webgis:webgis_dev_password@postgis:5432/webgis")
POLL_SECONDS = int(os.getenv("WORKER_POLL_SECONDS", "5"))

IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def load_json(value: object) -> dict:
    if isinstance(value, str):
        return json.loads(value)
    if isinstance(value, dict):
        return value
    return {}


def safe_identifier(value: str, fallback: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]", "_", value.strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text or text[0].isdigit():
        text = fallback
    return text[:63]


def assert_identifier(value: str, field: str) -> None:
    if not IDENTIFIER_RE.match(value):
        raise ValueError(f"Invalid {field}: {value}")


def pg_type(data_type: str, is_geometry: bool) -> sql.Composable:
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
    if normalized == "date":
        return sql.SQL("date")
    if normalized in {"datetime", "timestamp", "timestamptz"}:
        return sql.SQL("timestamptz")
    return sql.SQL("text")


def claim_task() -> dict | None:
    with get_conn() as conn:
        return conn.execute(
            """
            WITH next_task AS (
                SELECT id
                FROM ops.tasks
                WHERE status = 'pending'
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE ops.tasks t
            SET status = 'running',
                progress = 5,
                started_at = COALESCE(started_at, now()),
                message = 'Worker 已领取任务'
            FROM next_task
            WHERE t.id = next_task.id
            RETURNING t.*
            """
        ).fetchone()


def finish_task(task_id: str, message: str, result: dict | None = None) -> None:
    with get_conn() as conn:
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
            (message, json.dumps(result or {}), task_id),
        )


def fail_task(task_id: str, message: str, error: Exception) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE ops.tasks
            SET status = 'failed',
                progress = 100,
                message = %s,
                error_message = %s,
                finished_at = now()
            WHERE id = %s
            """,
            (message, str(error), task_id),
        )


def run_quality_check(task: dict) -> None:
    resource_id = task["resource_id"]
    if not resource_id:
        raise ValueError("quality_check task requires resource_id")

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

        items = []
        if file_stats["file_count"] == 0:
            items.append(("block", "missing_file", "资源还没有上传文件，无法进入入库或发布流程。"))
        elif file_stats["primary_count"] == 0:
            items.append(("warn", "missing_primary_file", "资源已有文件，但没有设置主文件。"))
        if not metadata_exists:
            items.append(("warn", "missing_metadata", "资源还没有填写数据集元数据。"))
        if field_count == 0:
            items.append(("suggest", "missing_fields", "资源还没有字段字典。"))

        severities = {item[0] for item in items}
        overall = "block" if "block" in severities else "warn" if "warn" in severities else "pass"
        penalties = {"block": 40, "warn": 15, "suggest": 5}
        score = max(0, 100 - sum(penalties[item[0]] for item in items))

        check = conn.execute(
            """
            INSERT INTO app.quality_checks (resource_id, task_id, overall_status, score)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (resource_id, task["id"], overall, score),
        ).fetchone()
        for severity, item_code, message in items:
            conn.execute(
                """
                INSERT INTO app.quality_check_items (check_id, severity, item_code, message)
                VALUES (%s, %s, %s, %s)
                """,
                (check["id"], severity, item_code, message),
            )
        conn.execute(
            """
            UPDATE app.data_resources
            SET quality_status = %s,
                lifecycle_status = CASE
                    WHEN %s = 'block' THEN 'check_failed'
                    WHEN lifecycle_status IN ('draft', 'uploaded', 'check_failed') THEN 'checked'
                    ELSE lifecycle_status
                END
            WHERE id = %s
            """,
            (overall, overall, resource_id),
        )
    finish_task(task["id"], "质量检查完成", {"overall_status": overall, "score": score, "item_count": len(items)})


def infer_value_type(value: str | None) -> str:
    if value is None or value == "":
        return "text"
    lowered = value.lower()
    if lowered in {"true", "false"}:
        return "boolean"
    try:
        int(value)
        return "integer"
    except ValueError:
        pass
    try:
        float(value)
        return "double"
    except ValueError:
        return "text"


def upsert_field(conn, resource_id: str, field_name: str, data_type: str, sample_values: list | None = None, is_geometry: bool = False) -> None:
    conn.execute(
        """
        INSERT INTO app.dataset_fields (
            resource_id, field_name, data_type, sample_values, is_geometry,
            is_display, is_queryable, is_filterable, sensitivity_level
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'internal')
        ON CONFLICT (resource_id, field_name) DO UPDATE SET
            data_type = EXCLUDED.data_type,
            sample_values = EXCLUDED.sample_values,
            is_geometry = EXCLUDED.is_geometry
        """,
        (
            resource_id,
            field_name,
            data_type,
            json.dumps(sample_values or []),
            is_geometry,
            not is_geometry,
            not is_geometry,
            not is_geometry,
        ),
    )


def parse_csv_file(conn, resource_id: str, path: Path) -> dict:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        headers = reader.fieldnames or []
        samples: dict[str, list] = {header: [] for header in headers}
        types: dict[str, str] = {header: "text" for header in headers}
        row_count = 0
        for row in reader:
            row_count += 1
            for header in headers:
                value = row.get(header)
                if value and len(samples[header]) < 5:
                    samples[header].append(value)
                inferred = infer_value_type(value)
                if types[header] == "text" or inferred == "text":
                    types[header] = inferred if types[header] != "text" else inferred
        for header in headers:
            upsert_field(conn, resource_id, header, types.get(header, "text"), samples.get(header, []))
    return {"dataset_type": "table", "row_count": row_count, "field_count": len(headers)}


def parse_geojson_file(conn, resource_id: str, path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    features = data.get("features") or []
    properties: dict[str, list] = {}
    geometry_type = None
    bbox = data.get("bbox")
    for feature in features[:200]:
        geometry = feature.get("geometry") or {}
        geometry_type = geometry_type or geometry.get("type")
        for key, value in (feature.get("properties") or {}).items():
            properties.setdefault(key, [])
            if value is not None and len(properties[key]) < 5:
                properties[key].append(value)
    for key, values in properties.items():
        sample = next((value for value in values if value is not None), None)
        upsert_field(conn, resource_id, key, infer_value_type(str(sample)) if sample is not None else "text", values)
    upsert_field(conn, resource_id, "geom", "geometry", [], is_geometry=True)
    return {
        "dataset_type": "vector",
        "row_count": len(features),
        "field_count": len(properties) + 1,
        "geometry_type": geometry_type,
        "bbox": bbox,
    }


def parse_zip_file(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        names = [Path(name).suffix.lower() for name in archive.namelist()]
    required = {".shp", ".dbf", ".shx"}
    missing = sorted(required - set(names))
    return {
        "dataset_type": "vector",
        "archive_type": "shapefile_zip",
        "complete": not missing,
        "missing_extensions": missing,
    }


def run_parse_file(task: dict) -> None:
    resource_id = task["resource_id"]
    payload = load_json(task.get("payload"))
    file_id = payload.get("file_id")
    if not resource_id or not file_id:
        raise ValueError("parse_file task requires resource_id and file_id")

    with get_conn() as conn:
        file_row = conn.execute(
            "SELECT * FROM app.resource_files WHERE id = %s AND resource_id = %s",
            (file_id, resource_id),
        ).fetchone()
        if not file_row:
            raise ValueError("Resource file not found")
        conn.execute("UPDATE app.resource_files SET parse_status = 'running' WHERE id = %s", (file_id,))

        path = Path(file_row["storage_uri"])
        if not path.exists():
            raise FileNotFoundError(str(path))

        suffix = path.suffix.lower()
        if suffix == ".csv":
            result = parse_csv_file(conn, resource_id, path)
        elif suffix in {".json", ".geojson"}:
            result = parse_geojson_file(conn, resource_id, path)
        elif suffix == ".zip":
            result = parse_zip_file(path)
        else:
            result = {"dataset_type": "document" if suffix in {".pdf", ".docx", ".md", ".txt"} else "unknown"}

        conn.execute(
            """
            UPDATE app.resource_files
            SET parse_status = 'success',
                parse_result = %s
            WHERE id = %s
            """,
            (json.dumps(result), file_id),
        )
        conn.execute(
            """
            UPDATE app.data_resources
            SET lifecycle_status = CASE
                WHEN lifecycle_status IN ('draft', 'uploaded') THEN 'checked'
                ELSE lifecycle_status
            END
            WHERE id = %s
            """,
            (resource_id,),
        )
    finish_task(task["id"], "文件解析完成", result)


def run_ingest(task: dict) -> None:
    resource_id = task["resource_id"]
    if not resource_id:
        raise ValueError("ingest task requires resource_id")
    payload = load_json(task.get("payload"))
    target_schema = payload.get("target_schema", "gis")
    target_table = payload.get("target_table")

    with get_conn() as conn:
        resource = conn.execute("SELECT * FROM app.data_resources WHERE id = %s", (resource_id,)).fetchone()
        if not resource:
            raise ValueError("Resource not found")
        target_table = target_table or safe_identifier(resource["resource_code"], "dataset")
        assert_identifier(target_schema, "target_schema")
        assert_identifier(target_table, "target_table")

        job = conn.execute(
            """
            INSERT INTO app.ingest_jobs (
                resource_id, task_id, target_schema, target_table, write_mode,
                geom_column, srid, status, import_options, field_mapping, started_at
            )
            VALUES (%s, %s, %s, %s, 'create', %s, %s, 'running', %s, '{}'::jsonb, now())
            RETURNING *
            """,
            (
                resource_id,
                task["id"],
                target_schema,
                target_table,
                payload.get("geom_column"),
                payload.get("srid"),
                json.dumps(payload),
            ),
        ).fetchone()

        fields = conn.execute(
            """
            SELECT field_name, data_type, is_geometry
            FROM app.dataset_fields
            WHERE resource_id = %s
            ORDER BY sort_order, field_name
            """,
            (resource_id,),
        ).fetchall()

        columns = [sql.SQL("id bigserial PRIMARY KEY"), sql.SQL("resource_id uuid NOT NULL DEFAULT {}").format(sql.Literal(resource_id))]
        seen = {"id", "resource_id"}
        geom_column = payload.get("geom_column")
        for field in fields:
            column_name = safe_identifier(field["field_name"], "field")
            if column_name in seen:
                continue
            seen.add(column_name)
            if field["is_geometry"] and not geom_column:
                geom_column = column_name
            columns.append(sql.SQL("{} {}").format(sql.Identifier(column_name), pg_type(field["data_type"], field["is_geometry"])))
        if geom_column and geom_column not in seen:
            columns.append(sql.SQL("{} geometry").format(sql.Identifier(geom_column)))

        conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(target_schema)))
        conn.execute(
            sql.SQL("CREATE TABLE IF NOT EXISTS {}.{} ({})").format(
                sql.Identifier(target_schema),
                sql.Identifier(target_table),
                sql.SQL(", ").join(columns),
            )
        )
        if geom_column:
            conn.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {} ON {}.{} USING GIST ({})").format(
                    sql.Identifier(f"idx_{target_table}_{geom_column}"),
                    sql.Identifier(target_schema),
                    sql.Identifier(target_table),
                    sql.Identifier(geom_column),
                )
            )

        conn.execute(
            """
            UPDATE app.ingest_jobs
            SET status = 'success', finished_at = now()
            WHERE id = %s
            """,
            (job["id"],),
        )
        conn.execute(
            """
            UPDATE app.dataset_metadata
            SET table_schema = %s,
                table_name = %s,
                geom_column = COALESCE(%s, geom_column),
                srid = COALESCE(%s, srid),
                updated_at = now()
            WHERE resource_id = %s
            """,
            (target_schema, target_table, geom_column, payload.get("srid"), resource_id),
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
    finish_task(task["id"], "PostGIS 入库表已准备完成", {"target_schema": target_schema, "target_table": target_table})


def dispatch(task: dict) -> None:
    task_type = task["task_type"]
    if task_type == "parse_file":
        run_parse_file(task)
    elif task_type == "quality_check":
        run_quality_check(task)
    elif task_type == "ingest":
        run_ingest(task)
    else:
        raise ValueError(f"Unsupported task_type: {task_type}")


def main() -> None:
    print(f"WebGIS worker started. DATABASE_URL={DATABASE_URL}", flush=True)
    while True:
        task = claim_task()
        if not task:
            time.sleep(POLL_SECONDS)
            continue
        try:
            print(f"Running task {task['id']} ({task['task_type']})", flush=True)
            dispatch(dict(task))
        except Exception as exc:
            fail_task(task["id"], "Worker 执行失败", exc)
            print(f"Task {task['id']} failed: {exc}", flush=True)


if __name__ == "__main__":
    main()
