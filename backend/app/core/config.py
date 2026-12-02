from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # No default on purpose: the connection string (and its credentials) must
    # come from the environment / .env, never from source control.
    database_url: str

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        # Managed Postgres providers (e.g. Render) hand out a plain
        # "postgresql://" URL, which SQLAlchemy defaults to psycopg2 - but
        # this project installs psycopg3. Force the "+psycopg" driver so
        # both local (.env) and provider-supplied URLs work the same way.
        if v.startswith("postgresql://"):
            return "postgresql+psycopg://" + v[len("postgresql://"):]
        return v
    # No default on purpose, same reasoning as database_url: a well-known
    # fallback secret would let anyone forge tokens if this var is ever left
    # unset, silently, instead of the app failing to start.
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    # Origins the dashboard is served from - browsers block cross-origin
    # requests unless the API explicitly allows the calling origin. Defaults
    # cover Vite's dev server on both hostnames; override via
    # CORS_ALLOWED_ORIGINS (comma-separated) once the dashboard is deployed.
    cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # The access-token cookie (see auth.py) is only sent back by the browser
    # when `Secure` is set and the request is HTTPS. True is correct for
    # every real deployment; set COOKIE_SECURE=false only for local HTTP
    # development, where a Secure cookie would silently never reach the
    # backend at all.
    cookie_secure: bool = True

    # LLM-as-judge evaluators (see app/evaluation/llm_judge.py) need a real
    # model call. No default - left unset, judge evaluators are skipped
    # entirely rather than failing noisily, so local/test environments
    # without this key still work.
    anthropic_api_key: str | None = None

    # Forgot-password emails (app/core/email.py), sent via Resend's REST API.
    # No default, same reasoning as anthropic_api_key: unset means "don't
    # actually send," not "fail noisily" - forgot-password still returns its
    # normal response either way (see api/auth.py), it just has no email to
    # show for it locally/in tests.
    resend_api_key: str | None = None
    # Resend's shared test sending domain - works with no DNS/domain setup,
    # fine for a demo project. Override once a verified sending domain exists.
    resend_from_email: str = "onboarding@resend.dev"
    # Where the dashboard lives - used to build the reset-password link in
    # the email body. Defaults to the Vite dev server; override in production.
    frontend_url: str = "http://localhost:5173"

    # OAuth client ID from Google Cloud Console (Credentials -> OAuth client
    # ID -> Web application). Not a secret - it's embedded in the dashboard's
    # JS bundle either way - but still has no default: left unset, the
    # audience check in app/core/google_auth.py can never match, so
    # /api/v1/auth/google just rejects every sign-in attempt rather than
    # silently accepting a token issued for someone else's app.
    google_client_id: str | None = None

    @property
    def cors_allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


settings = Settings()
