"""What people can type to create an account."""

import pytest

from src.domain.exceptions import InvalidEmailError, InvalidPasswordError, InvalidUsernameError
from src.domain.model.user import check_password, clean_email, clean_username


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("alice@example.com", "alice@example.com"),
        ("  Alice@Example.COM\n", "alice@example.com"),
        ("a.b+shop@mail.example.co.uk", "a.b+shop@mail.example.co.uk"),
        (f"{'a' * 242}@example.com", f"{'a' * 242}@example.com"),
    ],
)
def test_valid_email(typed: str, kept: str) -> None:
    assert clean_email(typed) == kept


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "alice",
        "alice@",
        "@example.com",
        "alice@example",
        "alice@@example.com",
        "alice@example..com",
        "alice@-example.com",
        "alice bob@example.com",
        "alice@example.com, bob@example.com",
        "alice\x00@example.com",
        "élise@example.com",
        f"{'a' * 243}@example.com",
    ],
)
def test_invalid_email(typed: str) -> None:
    with pytest.raises(InvalidEmailError):
        clean_email(typed)


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("Ali", "Ali"),
        ("a" * 30, "a" * 30),
        ("  Alice  ", "Alice"),
        ("Élise Martin", "Élise Martin"),
        ("E\u0301lise", "\u00c9lise"),
    ],
)
def test_valid_username(typed: str, kept: str) -> None:
    assert clean_username(typed) == kept


@pytest.mark.parametrize(
    "typed",
    [
        pytest.param("", id="empty"),
        pytest.param("Al", id="too short"),
        pytest.param("a" * 31, id="too long"),
        pytest.param("  Al  ", id="too short without the spaces around it"),
        pytest.param("Al\u200bice", id="invisible character that imitates Alice"),
        pytest.param("Al\nice", id="two lines"),
        pytest.param("Al\x00ice", id="null character"),
    ],
)
def test_invalid_username(typed: str) -> None:
    with pytest.raises(InvalidUsernameError):
        clean_username(typed)


def test_a_password_has_at_least_8_characters() -> None:
    check_password("12345678")

    with pytest.raises(InvalidPasswordError):
        check_password("1234567")
