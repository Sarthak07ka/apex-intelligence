from __future__ import annotations

from pathlib import Path
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    apex_env: str = Field(default="development")
    apex_host: str = Field(default="127.0.0.1")
    apex_port: int = Field(default=8000)
    apex_data_dir: Path = Field(default=ROOT_DIR / "data")
    apex_workstation_dir: Optional[Path] = None
    apex_registry_dir: Path = Field(default=ROOT_DIR / "registry")
    apex_cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"
    )

    openf1_api_key: str = Field(default="")
    openf1_base_url: str = Field(default="https://api.openf1.org/v1")
    jolpica_base_url: str = Field(default="https://api.jolpi.ca/ergast/f1")

    openai_api_key: str = Field(default="")
    apex_llm_model: str = Field(default="gpt-4o-mini")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.apex_cors_origins.split(",") if o.strip()]

    @property
    def raw_dir(self) -> Path:
        return self.apex_data_dir / "raw"

    @property
    def fastf1_cache_dir(self) -> Path:
        return self.apex_data_dir / "fastf1_cache"

    @property
    def parquet_dir(self) -> Path:
        return self.apex_data_dir / "parquet"

    @property
    def sqlite_path(self) -> Path:
        return self.apex_data_dir / "apex_ops.db"

    @property
    def duckdb_path(self) -> Path:
        return self.apex_data_dir / "apex_analytical.duckdb"

    @property
    def models_dir(self) -> Path:
        return self.apex_data_dir / "models"

    @property
    def research_dir(self) -> Path:
        return self.apex_data_dir / "research"

    def ensure_dirs(self) -> None:
        for d in [
            self.apex_data_dir,
            self.raw_dir,
            self.fastf1_cache_dir,
            self.parquet_dir,
            self.models_dir,
            self.research_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
