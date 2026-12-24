import pytest

from src.config import Settings, load_settings


@pytest.fixture(scope="session")
def settings() -> Settings:
    """The values docker-compose.yml uses: .env.example, overridden by .env."""
    return load_settings(env_file=(".env.example", ".env"))
