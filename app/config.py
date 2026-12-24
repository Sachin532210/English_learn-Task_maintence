"""Application settings, loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── App ────────────────────────────────────────────────────────────
    app_name: str = "SAISH"
    environment: str = "development"
    # MySQL 8 via aiomysql. Point this at any MySQL server (or, for throwaway
    # tests, a sqlite+aiosqlite URL). See scripts/mysql_dev.ps1 for the local
    # project-owned MySQL instance that matches this default.
    database_url: str = (
        "mysql+aiomysql://saish:saish_dev_password@127.0.0.1:3307/saish?charset=utf8mb4"
    )
    data_dir: str = "data"
    default_tz: str = "Asia/Kolkata"
    currency_symbol: str = "₹"

    # The WhatsApp number (digits only) the dashboard acts as.
    dashboard_wa_id: str = "919999999999"
    # Optional shared secret protecting /api when deployed publicly.
    dashboard_token: str = ""
    # Account creation is only available inside the signed-in admin's dashboard
    # (username Sachin) — there is no public sign-up screen.
    allow_signup: bool = True
    # SAISH's own WhatsApp number, shown on the sign-in / settings screens.
    assistant_whatsapp_number: str = "918608853308"

    # ── Dashboard sign-in (username + password) ──────────────────────
    # Leave both password fields empty to keep the dashboard open (or use
    # DASHBOARD_TOKEN). Prefer DASHBOARD_PASSWORD_HASH: generate one with
    #   python scripts\hash_password.py
    dashboard_username: str = "Sachin"
    dashboard_password: str = ""
    dashboard_password_hash: str = ""
    # Signs the session cookie. If empty, one is derived from the credentials
    # above (sessions survive restarts, but changing the password logs everyone out).
    dashboard_session_secret: str = ""
    dashboard_session_days: int = 14

    # ── WhatsApp Cloud API ─────────────────────────────────────────────
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "saish-verify-token"
    whatsapp_app_secret: str = ""
    whatsapp_api_version: str = "v21.0"
    whatsapp_reminder_template: str = ""
    whatsapp_template_lang: str = "en"

    # ── AI provider (OpenAI-compatible) ────────────────────────────────
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout: float = 20.0
    stt_model: str = "whisper-1"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "nova"
    tts_enabled: bool = True
    enable_llm: bool = True

    # ── Scheduler ──────────────────────────────────────────────────────
    scheduler_enabled: bool = True
    scheduler_interval: float = 20.0

    # ── Paths / derived ────────────────────────────────────────────────
    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p

    @property
    def audio_dir(self) -> Path:
        return self.data_path / "audio"

    @property
    def login_enabled(self) -> bool:
        return bool(
            self.dashboard_username.strip()
            and (self.dashboard_password_hash or self.dashboard_password)
        )

    @property
    def signup_enabled(self) -> bool:
        """Account creation is switched on (admin-only, inside the admin's session)."""
        return bool(self.login_enabled and self.allow_signup)

    @property
    def auth_required(self) -> bool:
        """True when the /api surface is protected (by sign-in and/or a shared token)."""
        return bool(self.dashboard_token or self.login_enabled)

    @property
    def whatsapp_live(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_number_id)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.enable_llm and self.llm_api_key)

    @property
    def stt_enabled(self) -> bool:
        return self.llm_enabled

    @property
    def tts_active(self) -> bool:
        return bool(self.llm_enabled and self.tts_enabled)

    def ensure_dirs(self) -> None:
        (self.audio_dir / "in").mkdir(parents=True, exist_ok=True)
        (self.audio_dir / "out").mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
