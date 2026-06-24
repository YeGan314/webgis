from functools import lru_cache
from os import getenv
from pathlib import Path
from secrets import token_urlsafe


class Settings:
    def __init__(self) -> None:
        self.database_url = getenv(
            "DATABASE_URL",
            "postgresql://webgis:webgis_dev_password@127.0.0.1:5432/webgis",
        )
        self.upload_root = Path(getenv("UPLOAD_ROOT", "/data/uploads"))
        self.geoserver_public_url = getenv("GEOSERVER_PUBLIC_URL", "http://127.0.0.1:8080/geoserver")
        self.martin_public_url = getenv("MARTIN_PUBLIC_URL", "http://127.0.0.1:3000")
        self.jwt_secret_key = getenv("JWT_SECRET_KEY", "dev-only-" + token_urlsafe(32))
        self.jwt_algorithm = getenv("JWT_ALGORITHM", "HS256")
        self.access_token_expire_minutes = int(getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
