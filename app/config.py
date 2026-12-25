from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_hostname: str
    database_port: str
    database_name: str
    database_password: str
    database_username: str
    # Anyone who can guess this can sign in as anyone, so a blank or short one is refused.
    secret_key: str = Field(min_length=32)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 10080
    media_dir: Path = Path("media")
    max_image_mb: int = 20
    max_video_mb: int = 100
    # Comma-separated web origins allowed to call the API from another address.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Behind a proxy, the header it sets to the visitor's address (X-Real-IP on Railway).
    # Leave empty when there is no proxy, because visitors could fake it.
    client_ip_header: str = ""


settings = Settings()
