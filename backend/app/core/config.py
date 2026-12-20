from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./sparelink.db"
    secret_key: str = "development-only-change-me"
    gemini_api_key: str = ""
    cors_origins: str = "http://localhost:5173"
    environment: str = "development"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("database_url")
    @classmethod
    def use_psycopg3_driver(cls, value: str) -> str:
        # Neon and Render commonly provide postgresql:// URLs. This project
        # installs psycopg v3, so make that driver explicit for SQLAlchemy.
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.environment.lower() == "production":
            secret = self.secret_key.strip()
            insecure_defaults = {
                "development-only-change-me",
                "replace-with-a-long-random-secret",
                "changeme",
                "change-me",
            }
            if len(secret) < 32 or secret.lower() in insecure_defaults or len(set(secret)) < 8:
                raise ValueError("SECRET_KEY must be a unique random value of at least 32 characters in production")
            if not self.cors_origins.strip():
                raise ValueError("CORS_ORIGINS must include the deployed frontend URL in production")
        return self

settings = Settings()
