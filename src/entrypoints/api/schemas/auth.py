"""`SecretStr` hides its value when it is printed, so a password cannot end up in the logs."""

from typing import Literal, Self

from pydantic import BaseModel, Field, SecretStr

from src.domain.model.token import ACCESS_TOKEN_LIFETIME, Tokens
from src.entrypoints.api.schemas.base import RequestBody


class RegisterRequest(RequestBody):
    email: str = Field(description="Never shown to anyone else", examples=["alice@example.com"])
    username: str = Field(description="3 to 30 characters, public", examples=["Alice"])
    password: SecretStr = Field(description="At least 8 characters", examples=["a long password"])


class LoginRequest(RequestBody):
    email: str = Field(examples=["alice@example.com"])
    password: SecretStr = Field(examples=["a long password"])


class RefreshTokenRequest(RequestBody):
    refresh_token: SecretStr


class ChangePasswordRequest(RequestBody):
    current_password: SecretStr = Field(examples=["a long password"])
    new_password: SecretStr = Field(
        description="At least 8 characters", examples=["a longer password"]
    )


class TokensResponse(BaseModel):
    access_token: str = Field(description="To send in the header `Authorization: Bearer <token>`")
    refresh_token: str = Field(description="To exchange for new tokens. Works only once.")
    token_type: Literal["bearer"]
    expires_in: int = Field(description="Lifetime of the access token, in seconds")

    @classmethod
    def of(cls, tokens: Tokens) -> Self:
        return cls(
            access_token=tokens.access,
            refresh_token=tokens.refresh,
            token_type="bearer",  # noqa: S106
            expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
        )
