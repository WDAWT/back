"""Configuration, read from the environment and validated once at startup."""

from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from src.domain.exceptions import InvalidEmailError
from src.domain.model.user import clean_email

# The value of .env.example starts with this. It is public, so prod refuses it.
LOCAL_SECRET_PREFIX = "local-only"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    app_env: Literal["dev", "prod"]
    app_version: str = "0.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = []

    database_url: SecretStr
    jwt_secret: SecretStr = Field(min_length=32)

    # The address browsers use for this API, where the default images are.
    api_public_url: AnyHttpUrl

    s3_endpoint_url: AnyHttpUrl
    s3_public_url: AnyHttpUrl
    s3_region: str = "us-east-1"
    s3_bucket: str = Field(min_length=1)
    s3_access_key_id: SecretStr
    s3_secret_access_key: SecretStr

    # The front end, where the links of the e-mails lead.
    site_url: AnyHttpUrl
    smtp_host: str = Field(min_length=1)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: SecretStr = Field(min_length=1)
    smtp_password: SecretStr = Field(min_length=1)
    email_from: str

    # In France.
    restock_reminders_hour: int = Field(default=8, ge=0, le=23)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def require_asyncpg(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("must start with postgresql+asyncpg://")
        return value

    @field_validator("site_url", "api_public_url")
    @classmethod
    def refuse_more_than_an_address(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        # What comes right after it: the path and the token of a link, or the name of an image.
        if value.username or value.password or value.query is not None or "#" in str(value):
            raise ValueError("must be a plain address, such as https://example.com")
        return value

    @field_validator("smtp_username", "smtp_password")
    @classmethod
    def require_what_smtp_can_send(cls, value: SecretStr) -> SecretStr:
        text = value.get_secret_value()
        # A line break at the end is easy to add by mistake when creating a secret.
        if not text.isascii() or not text.isprintable():
            raise ValueError("must be printable ASCII characters, without a line break")
        return value

    @field_validator("email_from")
    @classmethod
    def require_an_address(cls, value: str) -> str:
        try:
            return clean_email(value)
        except InvalidEmailError as error:
            raise ValueError("must be an e-mail address, without a name") from error

    @model_validator(mode="after")
    def refuse_example_secret_in_prod(self) -> Settings:
        secret = self.jwt_secret.get_secret_value()
        if self.app_env == "prod" and secret.startswith(LOCAL_SECRET_PREFIX):
            raise ValueError("JWT_SECRET still has the public value of .env.example")
        return self

    @model_validator(mode="after")
    def protect_links_in_prod(self) -> Settings:
        # A link opens an account: nobody on the way may read it.
        if self.app_env == "prod" and self.site_url.scheme != "https":
            raise ValueError("SITE_URL must start with https:// in prod")
        if self.app_env == "prod" and self.smtp_security == "none":
            raise ValueError("SMTP_SECURITY cannot be none in prod")
        return self


class ConfigurationError(SystemExit):
    """Stops the process with a readable message instead of a stack trace."""


def load_settings(env_file: str | tuple[str, ...] | None = ".env") -> Settings:
    try:
        return Settings(_env_file=env_file)
    except ValidationError as error:
        # Only names and reasons: the values may be secrets.
        problems = [
            f"  - {'.'.join(str(part) for part in item['loc']).upper() or 'CONFIGURATION'}: "
            f"{'missing' if item['type'] == 'missing' else item['msg']}"
            for item in error.errors(include_input=False, include_context=False)
        ]
        lines = "\n".join(["Invalid configuration:", *problems, "See .env.example."])
        raise ConfigurationError(lines) from None
