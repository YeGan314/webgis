from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.config import get_settings
from app.db import get_conn
from app.schemas import LoginRequest, TokenResponse, UserRead
from app.security import create_access_token, get_current_user, hash_password, user_from_row, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest) -> TokenResponse:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM app.users WHERE username = %s AND status = 'active'",
            (payload.username,),
        ).fetchone()
        if not row or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
        user = user_from_row(conn, dict(row))
    permissions = [permission.code for permission in user.permissions]
    token = create_access_token(user.id, permissions)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=get_settings().access_token_expire_minutes,
        user=user,
    )


@router.post("/bootstrap-admin", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def bootstrap_admin(payload: LoginRequest) -> TokenResponse:
    with get_conn() as conn:
        user_count = conn.execute("SELECT count(*) AS count FROM app.users").fetchone()["count"]
        if user_count > 0:
            raise HTTPException(status_code=409, detail="Bootstrap is disabled after the first user is created")

        user = conn.execute(
            """
            INSERT INTO app.users (username, display_name, password_hash, status)
            VALUES (%s, %s, %s, 'active')
            RETURNING *
            """,
            (payload.username, payload.username, hash_password(payload.password)),
        ).fetchone()
        role = conn.execute("SELECT id FROM app.roles WHERE code = 'platform_admin'").fetchone()
        if role:
            conn.execute(
                "INSERT INTO app.user_roles (user_id, role_id) VALUES (%s, %s)",
                (user["id"], role["id"]),
            )
        user_read = user_from_row(conn, dict(user))

    permissions = [permission.code for permission in user_read.permissions]
    token = create_access_token(user_read.id, permissions)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=get_settings().access_token_expire_minutes,
        user=user_read,
    )


@router.get("/me", response_model=UserRead)
def me(current_user: UserRead = Depends(get_current_user)) -> UserRead:
    return current_user
