"""Application configuration via environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    log_level: str = "INFO"
    log_format: str = "json"
    host: str = "0.0.0.0"
    port: int = 8000

    browser_origin: str = ""
    browser_csrf_secret: SecretStr = SecretStr("")
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    oidc_allowed_emails: list[str] = []
    # Users who see Report bug (TDD 21), checked at each sign-in. Opt in only.
    report_bug_emails: list[str] = []
    # Request access (TDD 25): new emails accepted from the landing page per hour,
    # across everyone. Past it the form answers 429.
    access_requests_per_hour: int = 100

    # Hosted MCP OAuth (services/oauth.py): new client registrations accepted
    # per hour, across everyone. Registration needs no sign-in; past it, 429.
    oauth_registrations_per_hour: int = 100

    # Fernet key that encrypts Transaction source tokens at rest (decision T1).
    # Generate with `uv run python -c "from cryptography.fernet import Fernet;
    # print(Fernet.generate_key().decode())"`. Without it, sources cannot connect.
    source_secret_key: SecretStr = SecretStr("")
    ynab_api_url: str = "https://api.ynab.com/v1"

    # Logfire write token for performance traces (accanto.telemetry). Unset means
    # nothing is exported. See docs/technical/telemetry.md.
    logfire_token: SecretStr = SecretStr("")
    logfire_environment: str = "development"
    logfire_base_url: str = "https://logfire-us.pydantic.dev"

    database_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5433/accanto"

    # Built-in agent (TDD 03). AGENT_MODEL is an OpenRouter model id, or "stub"
    # for the deterministic test model (refused for a public HTTPS origin).
    # There is no operator key (TDD 24): each User's own or provisioned key pays
    # for their messages, and a User without one cannot use a real model. The
    # management key only creates and deletes provisioned keys
    # (python -m accanto.agent_keys).
    openrouter_management_key: SecretStr = SecretStr("")
    openrouter_api_url: str = "https://openrouter.ai/api/v1"
    agent_model: str = ""
    agent_reply_timeout: float = 90
    agent_concurrent_replies: int = 2
    agent_heartbeat_seconds: float = 15
    agent_history_turns: int = 10
    agent_retention_days: int = 30

    # Background jobs (TDD 11). A step must finish well inside its lease.
    job_concurrent_steps: int = 1
    job_step_timeout: float = 240
    job_stale_after: float = 600
    # Each step of `python -m accanto.jobs.tick` has its own deadline.
    job_tick_step_timeout: float = 300

    # Notifications over Web Push (TDD 20). VAPID_PRIVATE_KEY is a raw base64url
    # P-256 key from `just vapid-keys`; unset hides Notifications and sends
    # nothing. It is checked where it is used (services.push.sender_for): a
    # settings validation error would echo every configured value. Local tests
    # only: PUSH_RECORD_FILE receives payloads instead of a push service, and
    # only with a loopback http BROWSER_ORIGIN.
    vapid_private_key: SecretStr = SecretStr("")
    push_record_file: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    def email_allowed(self, email: object) -> bool:
        """Whether ``email`` is on the allowlist. Email case never matters."""
        return isinstance(email, str) and email.strip().casefold() in {
            allowed.strip().casefold() for allowed in self.oidc_allowed_emails
        }


settings = Settings()
