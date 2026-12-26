"""`SecretStr` hides its value when it is printed, so a password cannot end up in the logs."""

from typing import Literal, Self

from pydantic import BaseModel, Field, SecretStr

from src.domain.model.email import Language
from src.domain.model.token import ACCESS_TOKEN_LIFETIME, Tokens
from src.entrypoints.api.schemas.base import RequestBody

LANGUAGE = "Language of the e-mail"


class RegisterRequest(RequestBody):
    email: str = Field(description="Never shown to anyone else", examples=["alice@example.com"])
    username: str = Field(description="3 to 30 characters, public", examples=["Alice"])
    password: SecretStr = Field(description="At least 8 characters", examples=["a long password"])
    language: Language = Field(default=Language.FRENCH, description=LANGUAGE)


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


class ForgottenPasswordRequest(RequestBody):
    email: str = Field(examples=["alice@example.com"])
    language: Language = Field(default=Language.FRENCH, description=LANGUAGE)


class ResetPasswordRequest(RequestBody):
    token: SecretStr = Field(description="What follows `#token=` in the link")
    new_password: SecretStr = Field(
        description="At least 8 characters", examples=["a longer password"]
    )
    language: Language = Field(default=Language.FRENCH, description=LANGUAGE)


class VerifyEmailRequest(RequestBody):
    token: SecretStr = Field(description="What follows `#token=` in the link")


class EmailVerificationRequest(RequestBody):
    language: Language = Field(default=Language.FRENCH, description=LANGUAGE)


class CorrectEmailRequest(RequestBody):
    email: str = Field(description="The right address", examples=["alice@example.com"])
    current_password: SecretStr = Field(examples=["a long password"])
    language: Language = Field(default=Language.FRENCH, description=LANGUAGE)


class CorrectedEmailResponse(BaseModel):
    email: str
    link_sent: bool = Field(
        description="`false` when the limits allow no more links for now: the address has changed,"
        " and another link can be requested later"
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
