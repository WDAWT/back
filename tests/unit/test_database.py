import pytest

from src.adapters.sqlalchemy.database import is_behind


@pytest.mark.parametrize(
    ("revision", "behind"),
    [(None, True), ("first", True), ("second", False), ("from-a-newer-version", False)],
)
def test_is_behind(revision: str | None, behind: bool) -> None:
    assert is_behind(revision, known={"first", "second"}, latest="second") is behind
