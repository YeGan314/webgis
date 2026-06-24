from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import bcrypt
from jose import JWTError, jwt

from app.config import get_settings
from app.db import get_conn
from app.schemas import PermissionRead, RoleRead, UserRead

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: UUID, permissions: list[str]) -> str:
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": str(user_id),
        "permissions": permissions,
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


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


def user_from_row(conn, row: dict) -> UserRead:
    user_id = row["id"]
    return UserRead(
        id=user_id,
        username=row["username"],
        display_name=row["display_name"],
        email=row["email"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        roles=_roles_for(conn, user_id),
        permissions=_permissions_for(conn, user_id),
    )


def get_current_user(token: str | None = Depends(oauth2_scheme)) -> UserRead:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        user_id = UUID(payload["sub"])
    except (JWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM app.users WHERE id = %s AND status = 'active'", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="User is disabled or missing")
        return user_from_row(conn, dict(row))


def require_permission(permission_code: str):
    def dependency(current_user: UserRead = Depends(get_current_user)) -> UserRead:
        permissions = {permission.code for permission in current_user.permissions}
        if permission_code not in permissions:
            raise HTTPException(status_code=403, detail=f"Missing permission: {permission_code}")
        return current_user

    return dependency
