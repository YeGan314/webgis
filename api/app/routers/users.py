from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import sql
from psycopg.errors import CheckViolation, UniqueViolation

from app.db import get_conn
from app.schemas import (
    PermissionRead,
    RoleRead,
    UserCreate,
    UserListResponse,
    UserRead,
    UserRoleSet,
    UserUpdate,
)
from app.security import hash_password, require_permission, user_from_row

router = APIRouter(tags=["users"])


def _roles_for(conn, user_id: UUID) -> list[RoleRead]:
    rows = conn.execute(
        """
        SELECT r.*
        FROM app.roles r
        JOIN app.user_roles ur ON ur.role_id = r.id
        WHERE ur.user_id = %s
        ORDER BY r.code
        """,
        (user_id,),
    ).fetchall()
    return [RoleRead(**dict(row)) for row in rows]


def _permissions_for(conn, user_id: UUID) -> list[PermissionRead]:
    rows = conn.execute(
        """
        SELECT DISTINCT p.*
        FROM app.permissions p
        JOIN app.role_permissions rp ON rp.permission_id = p.id
        JOIN app.user_roles ur ON ur.role_id = rp.role_id
        WHERE ur.user_id = %s
        ORDER BY p.module, p.code
        """,
        (user_id,),
    ).fetchall()
    return [PermissionRead(**dict(row)) for row in rows]


def _to_user(conn, row: dict) -> UserRead:
    return user_from_row(conn, row)


@router.get("/roles", response_model=list[RoleRead])
def list_roles() -> list[RoleRead]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM app.roles ORDER BY code").fetchall()
    return [RoleRead(**dict(row)) for row in rows]


@router.get("/permissions", response_model=list[PermissionRead])
def list_permissions(module: str | None = None) -> list[PermissionRead]:
    query = "SELECT * FROM app.permissions"
    params: list[object] = []
    if module:
        query += " WHERE module = %s"
        params.append(module)
    query += " ORDER BY module, code"
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [PermissionRead(**dict(row)) for row in rows]


@router.get("/users", response_model=UserListResponse)
def list_users(
    q: str | None = Query(default=None, min_length=1),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> UserListResponse:
    clauses = []
    params: list[object] = []
    if q:
        clauses.append(sql.SQL("(username ILIKE %s OR display_name ILIKE %s OR email ILIKE %s)"))
        like = f"%{q}%"
        params.extend([like, like, like])
    if status_filter:
        clauses.append(sql.SQL("status = %s"))
        params.append(status_filter)
    where_sql = sql.SQL("")
    if clauses:
        where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses)

    with get_conn() as conn:
        total = conn.execute(
            sql.SQL("SELECT count(*) AS count FROM app.users {}").format(where_sql),
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            sql.SQL(
                """
                SELECT *
                FROM app.users
                {}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """
            ).format(where_sql),
            [*params, limit, offset],
        ).fetchall()
        items = [_to_user(conn, dict(row)) for row in rows]
    return UserListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    _current_user: UserRead = Depends(require_permission("system.manage_users")),
) -> UserRead:
    password_hash = payload.password_hash
    if payload.password:
        password_hash = hash_password(payload.password)
    try:
        with get_conn() as conn:
            row = conn.execute(
                """
                INSERT INTO app.users (username, display_name, email, password_hash, status)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING *
                """,
                (payload.username, payload.display_name, payload.email, password_hash, payload.status),
            ).fetchone()
            return _to_user(conn, dict(row))
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Username or email already exists") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid user settings") from exc


@router.get("/users/{user_id}", response_model=UserRead)
def get_user(user_id: UUID) -> UserRead:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.users WHERE id = %s", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found")
        return _to_user(conn, dict(row))


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    _current_user: UserRead = Depends(require_permission("system.manage_users")),
) -> UserRead:
    data = payload.model_dump(exclude_unset=True)
    if "password" in data:
        password = data.pop("password")
        if password:
            data["password_hash"] = hash_password(password)
    if not data:
        return get_user(user_id)
    assignments = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in data]
    params = list(data.values())
    params.append(user_id)
    try:
        with get_conn() as conn:
            row = conn.execute(
                sql.SQL("UPDATE app.users SET {} WHERE id = %s RETURNING *").format(
                    sql.SQL(", ").join(assignments)
                ),
                params,
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="User not found")
            return _to_user(conn, dict(row))
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="Username or email already exists") from exc
    except CheckViolation as exc:
        raise HTTPException(status_code=400, detail="Invalid user update") from exc


@router.put("/users/{user_id}/roles", response_model=UserRead)
def set_user_roles(
    user_id: UUID,
    payload: UserRoleSet,
    _current_user: UserRead = Depends(require_permission("system.manage_users")),
) -> UserRead:
    with get_conn() as conn:
        user = conn.execute("SELECT * FROM app.users WHERE id = %s", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        roles = conn.execute(
            "SELECT * FROM app.roles WHERE code = ANY(%s)",
            (payload.role_codes,),
        ).fetchall()
        found = {role["code"] for role in roles}
        missing = set(payload.role_codes) - found
        if missing:
            raise HTTPException(status_code=400, detail=f"Unknown roles: {sorted(missing)}")
        conn.execute("DELETE FROM app.user_roles WHERE user_id = %s", (user_id,))
        for role in roles:
            conn.execute(
                "INSERT INTO app.user_roles (user_id, role_id) VALUES (%s, %s)",
                (user_id, role["id"]),
            )
        user = conn.execute("SELECT * FROM app.users WHERE id = %s", (user_id,)).fetchone()
        return _to_user(conn, dict(user))
