import pytest

from src.config import Settings

VALID_ENV = {
    "APP_ENV": "dev",
    "APP_VERSION": "1.2.3",
    "CORS_ORIGINS": "https://front.example",
    "DATABASE_URL": "postgresql+asyncpg://user:db-password@localhost:5432/test",
    "JWT_SECRET": "a-test-secret-that-is-long-enough",
    "API_PUBLIC_URL": "https://api.example",
    "S3_ENDPOINT_URL": "http://localhost:9000",
    "S3_PUBLIC_URL": "http://localhost:9000",
    "S3_BUCKET": "test",
    "S3_ACCESS_KEY_ID": "access-key",
    "S3_SECRET_ACCESS_KEY": "s3-password",
    "SITE_URL": "https://front.example",
    "SMTP_HOST": "smtp.example",
    "SMTP_USERNAME": "smtp-user",
    "SMTP_PASSWORD": "smtp-password",
    "EMAIL_FROM": "no-reply@front.example",
}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """A complete, valid environment, whatever the shell or the .env file contain."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in VALID_ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch
