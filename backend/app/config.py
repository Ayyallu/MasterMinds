import logging
import re
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Async SQLAlchemy connection string, e.g.
    # postgresql+asyncpg://user:password@localhost:5432/masterminds
    database_url: str = (
        "postgresql+asyncpg://masterminds:masterminds@localhost:5432/masterminds"
    )

    # Explicit frontend origin allowed by CORS. Never a wildcard while
    # credentials are allowed.
    frontend_origin: str = "http://localhost:3000"

    # Seconds allowed for the database readiness probe before it is treated
    # as unhealthy.
    health_db_timeout_seconds: float = 3.0

    environment: str = "development"

    # Async SQLAlchemy connection-pool sizing (tune per hosting model).
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout_seconds: int = 30
    db_pool_recycle_seconds: int = 1800

    # --- Auth / security ---
    # JWT signing secret for access tokens. The default is a development-only
    # value and is rejected at startup when environment == "production".
    jwt_secret: str = "dev-insecure-change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    # When the reply to a refresh is lost on a bad network, the same request
    # sent again within this many seconds gets the same new token (B5). 0
    # turns it off: every second use of a refresh token ends the session.
    refresh_grace_seconds: int = Field(default=30, ge=0, le=60)
    password_reset_ttl_minutes: int = 30

    # httpOnly refresh cookie (US-06). The browser reaches the API through the
    # frontend's same-origin /api proxy, so the cookie is first-party and
    # scoped to the proxied auth path. Only set when the client asks for it
    # (X-Refresh-Cookie: 1); API scripts keep using the JSON body.
    refresh_cookie_name: str = "mm_refresh"
    refresh_cookie_path: str = "/api/auth"
    # None = Secure everywhere except local development (plain http).
    refresh_cookie_secure: bool | None = None
    # Shared secret the frontend proxy sends with the real client IP. When
    # unset, the X-Client-IP header is ignored (it could be spoofed).
    proxy_shared_secret: str = ""

    # Exam scheduler (US-20): each API instance runs a background tick that
    # moves exams live/closed and auto-publishes on time. Several instances
    # are safe. SCHEDULER_SECRET enables POST /internal/scheduler/tick for an
    # external cron (needed where idle instances sleep); unset = endpoint off.
    scheduler_enabled: bool = True
    scheduler_interval_seconds: float = 30.0
    scheduler_secret: str = ""

    # Mobile app (US-103): versions below this are asked to update ("1.2.0";
    # unset = every version may be used), and the app's pages in the stores.
    mobile_min_version: str = ""
    mobile_android_url: str = ""
    mobile_ios_url: str = ""
    # Messages on phones (US-104): the JSON key of a Firebase service account.
    fcm_service_account: str = Field(default="", repr=False)

    # Login rate limiting (per identifier+IP, in-process window).
    login_max_attempts: int = 5
    login_window_seconds: int = 300
    # Audit events older than this many months are deleted once a day by the
    # scheduler (owner decision: keep 6 months). 0 keeps everything.
    audit_retention_months: int = 6
    # Per client IP, across all accounts (password spraying). Generous because
    # a college lab can sign in many students from one address.
    login_ip_max_per_minute: int = 300
    # Per client IP: self-registration, invitation accept, college registration
    # and password-reset requests. Reset requests are also limited per email.
    public_write_max_per_hour: int = 60
    reset_email_max_per_hour: int = 5

    # Signing in with a college's Google or Microsoft account (US-53). One
    # registration with each company for the whole platform; unset = off.
    # Redirect address to register there: PUBLIC_APP_URL + /login/sso
    google_client_id: str = ""
    google_client_secret: str = Field(default="", repr=False)
    microsoft_client_id: str = ""
    microsoft_client_secret: str = Field(default="", repr=False)

    # TOTP issuer label shown in authenticator apps.
    totp_issuer: str = "MasterMinds"
    # Super Admins must enrol in MFA before using any other endpoint (US-05).
    # May only be turned off in local development (e.g. the test suite).
    super_admin_mfa_required: bool = True

    # --- Account email (US-04) ---
    # "console" (default) delivers nothing, so one-time links are shown once in
    # the UI instead. "smtp" uses any SMTP relay; "resend" uses the Resend HTTPS
    # API (for hosts that block SMTP ports). Secrets come from the environment only.
    email_provider: str = "console"  # "console" | "smtp" | "resend"
    email_from: str = ""  # e.g. "MasterMinds <no-reply@example.edu>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_ssl: bool = False  # implicit TLS (port 465)
    resend_api_key: str = ""
    email_timeout_seconds: float = 10.0
    # Base URL for links in emails; defaults to frontend_origin.
    public_app_url: str = ""

    # --- AI question generation ---
    ai_provider: str = "mock"  # "mock" | "nvidia"
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    # meta/llama-3.1-8b-instruct reached end-of-life on NIM (2026-08-26).
    nvidia_model: str = "nvidia/nemotron-3-ultra-550b-a55b"
    # Encrypts AI provider keys saved in the portal (US-59). 32+ random
    # characters; unset = keys cannot be saved there. Changing it makes the
    # saved keys unreadable, so they must be entered again.
    ai_keys_secret: str = ""
    ai_max_pool_size: int = 50
    ai_retry_max: int = 2
    ai_request_timeout_seconds: float = 120.0  # per batch of up to 5 questions
    # US-119: requests for questions that one server process works on at once
    # (0 = this process leaves the queue to others).
    ai_queue_workers: int = 2
    ai_generation_max_per_window: int = 10
    ai_generation_window_seconds: int = 3600

    # Private document storage (filesystem for local/dev; object storage in prod).
    uploads_dir: str = "var/uploads"
    upload_max_bytes: int = 10 * 1024 * 1024  # 10 MiB
    upload_allowed_types: tuple[str, ...] = (
        "application/pdf",
        "text/plain",
        "text/csv",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "image/png",
        "image/jpeg",
    )

    # --- Observability (US-56) ---
    log_format: str = "text"  # "text" | "json" (one JSON object per line)
    log_level: str = "INFO"
    # "log" (default) only logs unhandled errors; "sentry" also sends them to
    # Sentry when SENTRY_DSN is set (request data and messages removed).
    error_tracker: str = "log"
    sentry_dsn: str = ""
    release_version: str = ""
    # Bearer token for GET /internal/metrics (Prometheus text). Unset = off.
    metrics_token: str = ""
    # Exam-time alert: while an exam is live, the API error rate (5xx) above
    # alert_error_rate in each of the last alert_window_minutes minutes alerts
    # the named owner by email and/or a JSON webhook (e.g. a Slack hook).
    alert_owner_email: str = ""
    alert_webhook_url: str = ""
    alert_error_rate: float = 0.01
    alert_window_minutes: int = 5
    alert_min_requests: int = 50
    alert_cooldown_minutes: int = 30
    ops_interval_seconds: float = 30.0

    # --- File storage (US-43) ---
    # "local" keeps files in uploads_dir (development; refused elsewhere unless
    # storage_allow_local=true for a persistent volume). "s3" = any
    # S3-compatible store (AWS S3, Cloudflare R2: set s3_endpoint_url). "db" =
    # file bytes in PostgreSQL (small deployments without object storage).
    storage_backend: str = "local"
    storage_allow_local: bool = False
    # STORAGE_BACKEND=db keeps file bytes in PostgreSQL; total capped (0 = no cap).
    db_storage_max_mb: int = 300
    s3_bucket: str = ""
    s3_prefix: str = "masterminds"
    s3_endpoint_url: str = ""
    s3_region: str = "auto"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    # Syllabus text sent to the AI in one request (US-43); longer documents
    # need pages or sections picked first.
    ai_source_max_chars: int = 12000

    # --- College chatbot (US-60 to US-65) ---
    # The Super Admin turns the chatbot on per college in the portal. False here
    # turns it off for every college at once, whatever the portal says.
    chat_enabled: bool = True

    _DEV_SECRET_DEFAULTS = frozenset({
        "dev-insecure-change-me", "", "changeme", "REPLACE_WITH_STRONG_RANDOM_SECRET",
    })
    _MIN_JWT_SECRET_LEN = 32

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def cookie_secure(self) -> bool:
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return not self.is_development

    @property
    def app_public_url(self) -> str:
        return self.public_app_url or self.frontend_origin

    @property
    def is_development(self) -> bool:
        """Only a local developer machine; staging/production are both deployed."""
        return self.environment.lower() in {"development", "dev", "local", "test"}

    def validate_production_secrets(self) -> None:
        """Raise if insecure development defaults are used in production."""
        # Any deployed environment (staging included) is reachable from the
        # internet, so a guessable signing secret would let anyone mint tokens.
        if not self.is_development and self.jwt_secret in self._DEV_SECRET_DEFAULTS:
            raise RuntimeError(
                "jwt_secret must be set to a strong value outside local "
                "development; the development default is not allowed."
            )
        if not self.is_development and len(self.jwt_secret) < self._MIN_JWT_SECRET_LEN:
            raise RuntimeError(
                f"jwt_secret must be at least {self._MIN_JWT_SECRET_LEN} characters "
                "outside local development."
            )

        if not self.is_development and not self.super_admin_mfa_required:
            raise RuntimeError(
                "super_admin_mfa_required can only be turned off in local development."
            )

        if not self.is_development and self.refresh_cookie_secure is False:
            raise RuntimeError(
                "refresh_cookie_secure can only be turned off in local development."
            )

        if self.proxy_shared_secret and len(self.proxy_shared_secret) < 32:
            # Only a warning: refusing to start would break running deployments.
            logging.getLogger("masterminds").warning(
                "PROXY_SHARED_SECRET is shorter than 32 characters; use a longer random value."
            )

        if self.ai_keys_secret and len(self.ai_keys_secret.strip()) < 32:
            raise RuntimeError("ai_keys_secret must be at least 32 characters (or unset).")

        if self.metrics_token and len(self.metrics_token) < 32:
            raise RuntimeError("metrics_token must be at least 32 characters (or unset).")

        if self.scheduler_secret and len(self.scheduler_secret) < 32:
            raise RuntimeError(
                "scheduler_secret must be at least 32 characters (or unset)."
            )

    @field_validator("mobile_min_version")
    @classmethod
    def _plain_version(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"\d{1,6}\.\d{1,6}\.\d{1,6}", value):
            raise ValueError("mobile_min_version must look like 1.2.0 (or be unset).")
        return value

    @field_validator("mobile_android_url", "mobile_ios_url")
    @classmethod
    def _https_store_page(cls, value: str) -> str:
        value = value.strip()
        if value and not value.startswith("https://"):
            raise ValueError("The app's store pages must start with https:// (or be unset).")
        return value

    @field_validator("frontend_origin")
    @classmethod
    def _no_wildcard_origin(cls, value: str) -> str:
        # Credentials are always allowed on the CORS middleware, so a wildcard
        # origin would be both invalid and insecure. Reject it explicitly.
        if value.strip() == "*":
            raise ValueError(
                "frontend_origin must be an explicit origin, not '*', "
                "because CORS credentials are enabled."
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
