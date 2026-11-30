"""Configuración tipada de la API REST cargada desde variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

_repo_root = Path(__file__).resolve().parent.parent
_dev_env = _repo_root / "secrets" / "deploy.dev.env"
load_dotenv(_dev_env if _dev_env.is_file() else _repo_root / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    """Parámetros de ejecución de la API sin secretos embebidos."""

    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    api_internal_token: str
    rate_limit_per_minute: int
    supabase_timeout_seconds: float
    log_level: str
    slack_signing_secret: str = ""
    slack_bot_token: str = ""
    slack_team_id: str = ""
    slack_approval_channel_id: str = ""
    slack_advisor_mapping: str = "{}"
    api_base_url: str = "http://127.0.0.1:8000"
    api_public_url: str = ""
    cors_allowed_origins: tuple[str, ...] = ()
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = 8.0

    @property
    def rest_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/rest/v1"

    @property
    def auth_url(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Construye y cachea la configuración a partir del entorno actual."""
    supabase_url = os.getenv("SUPABASE_URL", "http://127.0.0.1:54321").strip()
    anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    internal_token = os.getenv("API_INTERNAL_TOKEN", "").strip()
    rate_limit = int(os.getenv("API_RATE_LIMIT_PER_MINUTE", "120"))
    timeout = float(os.getenv("SUPABASE_TIMEOUT_SECONDS", "10.0"))
    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

    return Settings(
        supabase_url=supabase_url,
        supabase_anon_key=anon_key,
        supabase_service_role_key=service_role_key,
        api_internal_token=internal_token,
        rate_limit_per_minute=max(0, rate_limit),
        supabase_timeout_seconds=max(1.0, timeout),
        log_level=log_level,
        slack_signing_secret=os.getenv("SLACK_SIGNING_SECRET", "").strip(),
        slack_bot_token=os.getenv("SLACK_BOT_TOKEN", "").strip(),
        slack_team_id=os.getenv("SLACK_TEAM_ID", "").strip(),
        slack_approval_channel_id=os.getenv("SLACK_APPROVAL_CHANNEL_ID", "").strip(),
        slack_advisor_mapping=os.getenv("SLACK_ADVISOR_MAPPING", "{}").strip(),
        api_base_url=os.getenv("API_BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/"),
        api_public_url=os.getenv("API_PUBLIC_URL", os.getenv("API_BASE_URL", "http://127.0.0.1:8000")).strip().rstrip("/"),
        cors_allowed_origins=tuple(
            origin.strip().rstrip("/")
            for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
            if origin.strip() and origin.strip() != "*"
        ),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        smtp_from=os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "")).strip(),
        smtp_use_tls=os.getenv("SMTP_USE_TLS", "true").strip().lower() not in {"0", "false", "no"},
        smtp_use_ssl=os.getenv("SMTP_USE_SSL", "false").strip().lower() in {"1", "true", "yes"},
        smtp_timeout_seconds=max(1.0, float(os.getenv("SMTP_TIMEOUT_SECONDS", "8.0"))),
    )
