"""Typed settings. Every variable starts with OPSDESK_ (contract §2)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEV_JWT_SECRET = "dev-only-change-me"  # noqa: S105  # nosec B105 - public dev default, refused on staging/demo


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPSDESK_", env_file=REPO_ROOT / ".env", extra="ignore", env_ignore_empty=True
    )

    env: Literal["dev", "test", "staging", "demo"] = "dev"
    database_url: str = "postgresql+psycopg://opsdesk_app:opsdesk_app@localhost:5432/opsdesk"
    database_admin_url: str = "postgresql+psycopg://opsdesk_owner:opsdesk_owner@localhost:5432/opsdesk"
    jwt_secret: str = DEV_JWT_SECRET
    jwt_ttl_minutes: int = 480
    cors_origins: str = "http://localhost:5173"
    background_loops: bool = True  # event relay and job workers; tests run those step by step instead
    file_store_dir: Path = Path("./var/files")

    model_provider: Literal["scripted", "replay", "anthropic", "openai_compat"] = "scripted"
    model_fast: str = ""
    model_smart: str = ""
    model_vision: str = ""
    anthropic_api_key: str = ""
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    model_replay_dir: Path = Path("./var/model-replay")
    model_budget_inr_per_run: int = 25
    embeddings: Literal["fastembed", "hash"] = "fastembed"
    web_research_enabled: bool = False

    supplier_autoresponder: Literal["manual", "auto"] = "manual"
    supplier_autoresponder_delay_s: float = 20
    booking_confirm_delay_s: float = 3
    demo_scenario: str = "flagship"
    approval_threshold_inr: int = 50_000

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _refuse_dev_secret_when_deployed(self) -> Self:
        if self.env in ("staging", "demo") and (self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32):
            raise ValueError("OPSDESK_JWT_SECRET must be a private value of 32+ characters on staging and demo")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
