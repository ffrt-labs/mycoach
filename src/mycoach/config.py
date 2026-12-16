import logging
import os
from collections.abc import Mapping
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_PROMPT_CACHE_TTL = 300
DEFAULT_OPENROUTER_MODEL = "deepseek/deepseek-v4-pro"

# Dev-safe mode (#301): ``MYCOACH_ENV=dev-safe`` boots the app with fakes only, for an
# agent or a fresh worktree. It never reads ``.env`` and refuses to start while any
# setting in ``REAL_CREDENTIALS`` holds a value, so nothing real (Garmin, an LLM,
# Langfuse, email) can be reached. ``Settings.dev_safe`` is the one check the rest of
# the app asks.
DEV_SAFE = "dev-safe"
DEV_SAFE_DB_URL = "sqlite+aiosqlite:///./dev-safe.db"
DEV_SAFE_LLM_PROVIDER = "fake"
REAL_CREDENTIALS: Mapping[str, str] = {
    "garmin_email": "MYCOACH_GARMIN_EMAIL",
    "garmin_password": "MYCOACH_GARMIN_PASSWORD",
    "openrouter_api_key": "MYCOACH_OPENROUTER_API_KEY",
    "claude_code_oauth_token": "CLAUDE_CODE_OAUTH_TOKEN",
    "langfuse_base_url": "LANGFUSE_BASE_URL",
    "langfuse_public_key": "LANGFUSE_PUBLIC_KEY",
    "langfuse_secret_key": "LANGFUSE_SECRET_KEY",
    "email_resend_api_key": "MYCOACH_EMAIL_RESEND_API_KEY",
    "email_smtp_host": "MYCOACH_EMAIL_SMTP_HOST",
    "email_smtp_user": "MYCOACH_EMAIL_SMTP_USER",
    "email_smtp_password": "MYCOACH_EMAIL_SMTP_PASSWORD",
}
"""Setting -> the variable that sets it, for every credential dev-safe refuses."""


def _is_dev_safe(value: object) -> bool:
    return isinstance(value, str) and value.strip().lower() == DEV_SAFE


def dev_safe_requested(environ: Mapping[str, str] | None = None) -> bool:
    """Whether the process environment asks for dev-safe (names case-insensitive, as
    ``Settings`` reads them). Only the environment counts: ``.env`` is never read to
    find out, so a ``.env`` cannot switch dev-safe off."""
    environ = os.environ if environ is None else environ
    return any(
        name.lower() == "mycoach_env" and _is_dev_safe(value) for name, value in environ.items()
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="MYCOACH_",
        case_sensitive=False,
        # Ignore env vars that are no longer mapped to a setting (e.g. the
        # retired Hevy web-API credentials) so stale .env files don't break boot.
        extra="ignore",
        # A refused boot must not print the secrets it was given (#301).
        hide_input_in_errors=True,
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        init_kwargs = getattr(init_settings, "init_kwargs", {})
        if dev_safe_requested() or _is_dev_safe(init_kwargs.get("env")):
            # Dev-safe never reads .env: it holds the real credentials.
            return (init_settings, env_settings, file_secret_settings)
        return (init_settings, env_settings, dotenv_settings, file_secret_settings)

    # App
    env: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    timezone: str = "Europe/London"
    app_base_url: str = "http://localhost:8000"  # links back into emails (e.g. dashboard CTA)

    # Coaching targets. A 7-day steps average at or above this means "maintain"
    # (docs/research/health-metrics.md section 2, #196).
    steps_daily_target: int = 10_000
    # Zone 2 minutes a Mon-Sun week aims for, from the activities' HR zones: the lower
    # bound of the principles' 180-200 (docs/research/health-metrics.md section 6, #203).
    zone2_weekly_target_minutes: int = 180

    # The logger PWA's own origin once split out (e.g. https://logger.example.com).
    # Empty means it's still same-origin under /logger: no CORS is opened and
    # GET /logger keeps serving the shell directly instead of redirecting.
    logger_origin: str = ""

    # The Grafana dashboard over the Analytics views (#211), linked from the desktop
    # nav. Homelab-specific, so it's configured, never written down. Blank hides the
    # link.
    grafana_url: str = ""

    # Security
    encryption_key: str = ""  # Fernet key for encrypting credentials at rest

    # Database
    db_url: str = "sqlite+aiosqlite:///./mycoach.db"
    # Migration logins on Postgres (ticket #184): each history runs as its schema's owner
    # role, never as the DML-only runtime login in ``db_url``. Empty falls back to
    # ``db_url`` (SQLite, and the one-off cutover run as the instance's superuser).
    health_owner_db_url: str = ""
    # The health module's own runtime login (ticket #186): ``health_role`` only. ``db_url`` is
    # then the coaching login (``coaching_role`` only). Empty falls back to ``db_url``, which is
    # SQLite, and the interim single bridge login until the cutover (docs/migrations/186).
    health_db_url: str = ""
    # A gym-sourced canonical activity settles on a Garmin match or this many hours after its
    # start, whichever comes first (map #85, ticket #112).
    activity_settlement_deadline_hours: int = 24
    coaching_owner_db_url: str = ""

    # Garmin
    garmin_email: str = ""
    garmin_password: str = ""
    garmin_token_dir: Path = Field(default=Path(".garmin_tokens"))

    # Gym workouts arrive via the built-in Logger (POST /api/sources/import/workouts).

    # LLM Provider (openrouter, claude_code)
    llm_provider: str = "openrouter"

    # OpenRouter pay-as-you-go API (ADR 0004): prepaid credits that stop at
    # zero, zero retention and no training enforced on every request. Only
    # cardio-plan uses the weekly tier, so the daily model also writes the gym
    # adjustment and the weekly recap. Model slugs are OpenRouter's.
    openrouter_api_key: str = ""
    openrouter_model_daily: str = DEFAULT_OPENROUTER_MODEL
    openrouter_model_weekly: str = DEFAULT_OPENROUTER_MODEL

    # Claude Code CLI, billed against a Claude Pro subscription. The token is
    # the long-lived one from `claude setup-token`, under the CLI's own variable
    # name rather than a MYCOACH_ one. Model aliases, not dated IDs, so a
    # retired model ID can't break generation.
    claude_code_oauth_token: str = Field(
        default="",
        validation_alias=AliasChoices("claude_code_oauth_token", "CLAUDE_CODE_OAUTH_TOKEN"),
    )
    claude_code_model_daily: str = "sonnet"
    claude_code_model_weekly: str = "sonnet"

    # Langfuse tracing of coaching runs, under the SDK's own variable names.
    # On only when all three are set: the SDK's default base URL is Langfuse
    # Cloud, so keys without a base URL must never enable it. The base URL is
    # a deploy *variable*, the keys are secrets.
    langfuse_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("langfuse_base_url", "LANGFUSE_BASE_URL"),
    )
    langfuse_public_key: str = Field(
        default="",
        validation_alias=AliasChoices("langfuse_public_key", "LANGFUSE_PUBLIC_KEY"),
    )
    langfuse_secret_key: str = Field(
        default="",
        validation_alias=AliasChoices("langfuse_secret_key", "LANGFUSE_SECRET_KEY"),
    )
    # How long a coaching prompt fetched from Langfuse is served before it is
    # fetched again, in seconds (a failed refresh keeps the cached version).
    langfuse_prompt_cache_ttl: int = Field(
        default=DEFAULT_PROMPT_CACHE_TTL,
        ge=0,
        validation_alias=AliasChoices("langfuse_prompt_cache_ttl", "LANGFUSE_PROMPT_CACHE_TTL"),
    )

    # Email
    email_enabled: bool = False
    email_from: str = ""
    email_to: str = ""
    email_smtp_host: str = ""
    email_smtp_port: int = 587
    email_smtp_user: str = ""
    email_smtp_password: str = ""
    email_resend_api_key: str = ""
    # Dev-safe writes every email here instead of sending it (#302). Gitignored.
    email_outbox_dir: str = ".outbox"

    # Scheduler
    # Retired (#288): the scheduler runs on the athlete's clock, ``timezone`` at home
    # and a trip's time zone while travelling. Kept only so a deploy still setting it
    # to a different zone fails at startup instead of being silently ignored.
    scheduler_timezone: str = ""
    scheduler_sync_hour: int = 6
    scheduler_sync_minute: int = 0
    # Garmin uploads can land a day or more after the fact, so each sync
    # re-fetches a window rather than only the newest days. import_health_snapshot
    # fills nulls on re-fetch, so a wider window is pure recovery.
    scheduler_sync_lookback_days: int = 7
    scheduler_briefing_hour: int = 9
    scheduler_briefing_minute: int = 30
    # The briefing's own pre-generation sync, which runs on every tick of the
    # 15-minute retry poll rather than once a day. Deliberately far narrower
    # than scheduler_sync_lookback_days above: recovering a five-day-old late
    # upload is the 06:00 sync's job, and re-asking for it forty times a day
    # only risks throttling the account the poll depends on.
    scheduler_briefing_sync_lookback_days: int = 2
    scheduler_post_workout_hour: int = 7
    scheduler_post_workout_minute: int = 0
    scheduler_weekly_plan_day: str = "sun"
    scheduler_weekly_plan_hour: int = 18
    scheduler_weekly_plan_minute: int = 0
    scheduler_weekly_recap_day: str = "mon"
    scheduler_weekly_recap_hour: int = 7
    scheduler_weekly_recap_minute: int = 0

    @field_validator("langfuse_prompt_cache_ttl", mode="before")
    @classmethod
    def _empty_ttl_is_default(cls, value: object) -> object:
        # The deploy writes LANGFUSE_PROMPT_CACHE_TTL even when the GitHub
        # variable is unset, so an empty value must mean the default.
        if isinstance(value, str) and not value.strip():
            return DEFAULT_PROMPT_CACHE_TTL
        return value

    @field_validator("openrouter_model_daily", "openrouter_model_weekly", mode="before")
    @classmethod
    def _empty_openrouter_model_is_default(cls, value: object) -> object:
        # The deploy writes both model variables even when the GitHub variable
        # is unset, so an empty value must mean the default model.
        if isinstance(value, str) and not value.strip():
            return DEFAULT_OPENROUTER_MODEL
        return value

    @field_validator("grafana_url", mode="before")
    @classmethod
    def _blank_grafana_url_is_unset(cls, value: object) -> object:
        # The deploy writes the variable even when the GitHub variable is unset.
        return value.strip() if isinstance(value, str) else value

    @property
    def dev_safe(self) -> bool:
        """Running in dev-safe mode (#301): fakes only, nothing real reachable."""
        return _is_dev_safe(self.env)

    @property
    def emails_on(self) -> bool:
        """Whether the app builds and hands over its emails at all: when email is enabled,
        and always in dev-safe, whose only backend is the outbox (#302, #305). Outside
        dev-safe this is exactly ``email_enabled``, so no real send opens up."""
        return self.email_enabled or self.dev_safe

    @model_validator(mode="after")
    def _dev_safe_has_no_real_credentials(self) -> "Settings":
        """Dev-safe refuses to start with a real credential set, and defaults the LLM
        provider and the database to the fake provider and a throwaway SQLite file
        (never ``mycoach.db``, which holds personal data)."""
        if not self.dev_safe:
            return self
        present = [
            env_name
            for field, env_name in REAL_CREDENTIALS.items()
            if str(getattr(self, field)).strip()
        ]
        if present:
            raise ValueError(
                f"MYCOACH_ENV={DEV_SAFE} refuses to start with real credentials set: "
                f"{', '.join(present)}. Unset them: dev-safe uses fakes only."
            )
        if "llm_provider" not in self.model_fields_set:
            self.llm_provider = DEV_SAFE_LLM_PROVIDER
        elif self.llm_provider.lower() != DEV_SAFE_LLM_PROVIDER:
            raise ValueError(
                f"MYCOACH_ENV={DEV_SAFE} uses the fake LLM provider only, not "
                f"MYCOACH_LLM_PROVIDER={self.llm_provider!r}."
            )
        if "db_url" not in self.model_fields_set:
            self.db_url = DEV_SAFE_DB_URL
        return self

    @model_validator(mode="after")
    def _one_home_zone(self) -> "Settings":
        if self.scheduler_timezone and self.scheduler_timezone != self.timezone:
            raise ValueError(
                f"MYCOACH_SCHEDULER_TIMEZONE={self.scheduler_timezone} differs from "
                f"MYCOACH_TIMEZONE={self.timezone}. There is one home zone now: the "
                f"scheduler follows MYCOACH_TIMEZONE, or a trip's time zone while "
                f"travelling. Remove MYCOACH_SCHEDULER_TIMEZONE."
            )
        return self

    @model_validator(mode="after")
    def _require_llm_provider_key(self) -> "Settings":
        provider = self.llm_provider.lower()
        if provider == DEV_SAFE_LLM_PROVIDER and self.dev_safe:
            return self  # the fake provider needs no key, and exists in dev-safe only
        required_keys = {
            "claude_code": ("CLAUDE_CODE_OAUTH_TOKEN", self.claude_code_oauth_token),
            "openrouter": ("MYCOACH_OPENROUTER_API_KEY", self.openrouter_api_key),
        }
        if provider not in required_keys:
            raise ValueError(
                f"MYCOACH_LLM_PROVIDER={self.llm_provider!r} is not a recognized provider; "
                f"expected one of {sorted(required_keys)}."
            )
        key_env, key_value = required_keys[provider]
        if not key_value:
            raise ValueError(f"MYCOACH_LLM_PROVIDER={provider} but {key_env} is not set.")
        return self

    @model_validator(mode="after")
    def _require_email_config_when_enabled(self) -> "Settings":
        """Refuse to boot with email switched on but unable to actually send.

        The global email flag short-circuits every per-user preference check, so
        an enabled-but-unsendable configuration is silently mute in production.
        Fail fast instead: demand a resolvable backend and a recipient.
        """
        if not self.email_enabled or self.dev_safe:
            return self  # dev-safe's backend is the outbox (#302): no Resend, SMTP or recipient
        if not (self.email_resend_api_key or self.email_smtp_host):
            raise ValueError(
                "MYCOACH_EMAIL_ENABLED is true but no email backend is configured: "
                "set MYCOACH_EMAIL_RESEND_API_KEY or MYCOACH_EMAIL_SMTP_HOST."
            )
        if not self.email_to:
            raise ValueError(
                "MYCOACH_EMAIL_ENABLED is true but no recipient is configured: "
                "set MYCOACH_EMAIL_TO."
            )
        return self


def announce_email_config(settings: Settings) -> None:
    """Announce email delivery status loudly at startup.

    A fully-configured, enabled setup is validated at construction time. When
    email is switched off that is a legitimate choice, but it must be surfaced
    prominently rather than silently assumed — this is the class of mistake that
    left the app mute for its entire history.
    """
    if settings.dev_safe:
        logger.warning(
            "Dev-safe: emails are written to %s/, never sent.", settings.email_outbox_dir
        )
        return
    if not settings.email_enabled:
        logger.warning(
            "EMAIL IS DISABLED (MYCOACH_EMAIL_ENABLED is false) — no coaching emails will be sent."
        )


def get_settings() -> Settings:
    return Settings()
