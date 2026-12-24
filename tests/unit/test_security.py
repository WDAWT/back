"""The real tokens and the real password hash."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest

from src.adapters.security.password_hasher import Argon2PasswordHasher
from src.adapters.security.token_provider import JwtTokenProvider

SECRET = "a secret that is long enough to sign"
NOW = datetime(2027, 1, 15, 12, tzinfo=UTC)
LATER = NOW + timedelta(minutes=15)
USER = UUID("11111111-1111-4111-8111-111111111111")


def forge(claims: dict[str, object], secret: str = SECRET, algorithm: str = "HS256") -> str:
    return jwt.encode(claims, secret, algorithm)


def test_an_access_token_names_its_user_until_it_expires() -> None:
    provider = JwtTokenProvider(SECRET)

    token = provider.create_access_token(USER, expires_at=LATER)

    assert provider.read_access_token(token, NOW) == USER
    assert provider.read_access_token(token, LATER) is None


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("", id="empty"),
        pytest.param("not a token", id="text"),
        pytest.param(forge({"sub": str(USER), "exp": LATER}, "x" * 32), id="other secret"),
        pytest.param(forge({"sub": str(USER), "exp": LATER}, "", "none"), id="no signature"),
        pytest.param(forge({"sub": str(USER)}), id="no expiry"),
        pytest.param(forge({"exp": LATER}), id="no user"),
    ],
)
def test_a_forged_access_token_is_refused(token: str) -> None:
    assert JwtTokenProvider(SECRET).read_access_token(token, NOW) is None


def test_the_user_of_a_token_cannot_be_changed() -> None:
    header, _, signature = forge({"sub": str(USER), "exp": LATER}).split(".")
    payload = forge({"sub": str(uuid4()), "exp": LATER}, "x" * 32).split(".")[1]
    token = f"{header}.{payload}.{signature}"

    assert JwtTokenProvider(SECRET).read_access_token(token, NOW) is None


def test_refresh_tokens_are_random_and_stored_as_a_hash() -> None:
    provider = JwtTokenProvider(SECRET)
    tokens = {provider.create_refresh_token() for _ in range(100)}

    assert len(tokens) == 100
    for token in tokens:
        # 32 random bytes, written in base64.
        assert len(token) == 43
        # The size of the column.
        assert len(provider.hash_refresh_token(token)) == 64
        assert provider.hash_refresh_token(token) == provider.hash_refresh_token(token)


async def test_passwords_are_hashed_with_argon2() -> None:
    hasher = Argon2PasswordHasher()

    first, second = await hasher.hash("a long password"), await hasher.hash("a long password")

    assert first.startswith("$argon2id$")
    # Two users with the same password have different hashes.
    assert first != second
    assert await hasher.verify("a long password", first)
    assert not await hasher.verify("a long passworD", first)
