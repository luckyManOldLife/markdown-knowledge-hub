from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MKH_",
        env_file=".env",
        extra="ignore",
    )

    vault_path: Path = Path("./data/vault")
    max_note_bytes: int = 2 * 1024 * 1024
    cors_origins: str = "http://127.0.0.1:8095,http://localhost:8095"

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]
