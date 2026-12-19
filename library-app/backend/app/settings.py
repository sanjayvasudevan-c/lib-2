import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings


DEV_JWT_SECRET = "dev-insecure-change-me-in-production-32bytes"
DEV_JOB_SECRET = "dev-internal-job-secret"


class Settings(BaseSettings):
    # Fail closed: anything not explicitly 'dev' or 'development' is production.
    app_env: str = "prod"
    # Empty domain denies every user (fail closed).
    college_domain: str = "cit.edu.in"
    cors_origins: list[str] = [
        "http://localhost:8081",
        "http://localhost:19006",
        "http://localhost:5000",
        "http://127.0.0.1:8081",
        "http://127.0.0.1:5000",
    ]
    database_url: str = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://library:library_dev_password@127.0.0.1:5433/library_nav",
    )
    # No defaults outside dev: create_app refuses to start without real secrets (see check_secrets).
    jwt_secret: str = ""
    internal_job_secret: str = ""
    packs_dir: str = os.environ.get("PACKS_DIR", "")
    # APP_ENV=dev only: run reminders, stats, scheduled publishing and the weekly draft in the API process.
    dev_scheduler: bool = True
    # Optional real senders (console logger used when empty).
    brevo_api_key: str = ""
    mail_sender: str = ""

    @model_validator(mode="after")
    def _dev_secrets(self):
        if self.is_dev:
            self.jwt_secret = self.jwt_secret or DEV_JWT_SECRET
            self.internal_job_secret = self.internal_job_secret or DEV_JOB_SECRET
        return self

    def check_secrets(self) -> None:
        if self.is_dev:
            return
        bad = [n for n, v, dev in (("JWT_SECRET", self.jwt_secret, DEV_JWT_SECRET),
                                   ("INTERNAL_JOB_SECRET", self.internal_job_secret, DEV_JOB_SECRET))
               if not v or v == dev or v.startswith("change-me") or len(v) < (32 if n == "JWT_SECRET" else 16)]
        if bad:
            raise RuntimeError(f"refusing to start: set {' and '.join(bad)} (or APP_ENV=dev for local development)")

    @property
    def is_dev(self) -> bool:
        return self.app_env.lower() in ("dev", "development")


@lru_cache
def get_settings() -> Settings:
    return Settings()
