import os
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Kept temporarily for backward compatibility with existing tests; all routers mount unconditionally now.
    edition: Literal["free", "full"] = "full"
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
    jwt_secret: str = os.environ.get("JWT_SECRET", "dev-insecure-change-me-in-production-32bytes")
    internal_job_secret: str = os.environ.get("INTERNAL_JOB_SECRET", "dev-internal-job-secret")
    packs_dir: str = os.environ.get("PACKS_DIR", "")
    # Optional real senders (console logger used when empty).
    brevo_api_key: str = ""
    mail_sender: str = ""
    gcp_project: str = ""
    scheduler_sa_email: str = ""
    internal_audience: str = ""
    packs_bucket: str = ""

    @property
    def is_dev(self) -> bool:
        return self.app_env.lower() in ("dev", "development")


@lru_cache
def get_settings() -> Settings:
    return Settings()
