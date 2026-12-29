from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # One address for everything, or the separate values below.
    database_url: str = ""
    database_hostname: str
    database_port: str
    database_name: str
    database_password: str
    database_username: str
    database_sslmode: str = "prefer"
    # Anyone who can guess this can sign in as anyone, so a blank or short one is refused.
    secret_key: str = Field(min_length=32)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 10080
    media_dir: Path = Path("media")
    # Set this to keep uploads in S3-compatible storage. The usual AWS_... variables say where and who.
    media_bucket: str = ""
    max_image_mb: int = 20
    # Lower this on hosts with little memory: reading a photo takes several bytes for every pixel.
    max_image_megapixels: int = 60
    max_video_mb: int = 100
    # Comma-separated web origins allowed to call the API from another address.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Behind a proxy, the header it sets to the visitor's address (X-Real-IP on Railway).
    # Leave empty when there is no proxy, because visitors could fake it.
    client_ip_header: str = ""

    @model_validator(mode="before")
    @classmethod
    def split_database_url(cls, values: dict) -> dict:
        """Hosts usually give one DATABASE_URL. It replaces the separate database settings."""
        if not values.get("database_url"):
            return values
        url = make_url(values["database_url"])
        return values | {
            "database_hostname": url.host,
            "database_port": str(url.port or 5432),
            "database_name": url.database,
            "database_username": url.username,
            "database_password": url.password,
            "database_sslmode": url.query.get("sslmode", "prefer"),
        }


settings = Settings()
