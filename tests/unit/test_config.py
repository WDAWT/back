import re
from pathlib import Path

import pytest

from src.config import ConfigurationError, load_settings


def test_reads_the_environment(env: pytest.MonkeyPatch) -> None:
    env.setenv("CORS_ORIGINS", "https://a.example/, https://b.example")

    settings = load_settings(env_file=None)

    assert settings.app_version == "1.2.3"
    assert settings.cors_origins == ["https://a.example", "https://b.example"]


@pytest.mark.parametrize(
    "name", ["APP_ENV", "DATABASE_URL", "JWT_SECRET", "S3_BUCKET", "S3_SECRET_ACCESS_KEY"]
)
def test_names_the_missing_variable(env: pytest.MonkeyPatch, name: str) -> None:
    env.delenv(name)

    with pytest.raises(ConfigurationError, match=f"{name}: missing"):
        load_settings(env_file=None)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("JWT_SECRET", "too-short"),
        ("DATABASE_URL", "mysql://user:hunter2@localhost/db"),
        ("S3_ENDPOINT_URL", "hunter2"),
        ("RESTOCK_REMINDERS_HOUR", "24"),
        ("RESTOCK_REMINDERS_HOUR", "-1"),
    ],
)
def test_refuses_an_invalid_value_without_showing_it(
    env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    env.setenv(name, value)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)
    assert value not in str(error.value)


def test_prod_refuses_the_example_secret(env: pytest.MonkeyPatch) -> None:
    env.setenv("JWT_SECRET", "local-only-secret-do-not-use-on-a-server")
    load_settings(env_file=None)

    env.setenv("APP_ENV", "prod")
    with pytest.raises(ConfigurationError, match="JWT_SECRET"):
        load_settings(env_file=None)


def test_secrets_are_not_printed(env: pytest.MonkeyPatch) -> None:
    printed = repr(load_settings(env_file=None))

    for secret in ("db-password", "a-test-secret", "s3-password"):
        assert secret not in printed


def test_the_example_file_is_complete(env: pytest.MonkeyPatch) -> None:
    for name in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "S3_BUCKET", "S3_ENDPOINT_URL"):
        env.delenv(name)

    assert load_settings(env_file=".env.example").app_env == "dev"


def test_docker_compose_defaults_match_the_example_file() -> None:
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    example = Path(".env.example").read_text(encoding="utf-8")

    defaults = set(re.findall(r"\$\{(\w+):-([^}]*)\}", compose))

    assert defaults
    assert defaults <= set(re.findall(r"^(\w+)=(.*)$", example, re.MULTILINE))
