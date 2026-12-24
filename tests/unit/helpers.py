"""The people of the unit tests: nothing changes them, so they can be shared."""

from datetime import UTC, datetime
from uuid import uuid4

from src.domain.model.user import Role, User

CREATED = datetime(2027, 1, 1, tzinfo=UTC)


def a_user(name: str, *roles: Role) -> User:
    return User(
        id=uuid4(),
        email=f"{name.lower()}@example.com",
        username=name,
        password_hash="hash",
        roles=frozenset({Role.USER, *roles}),
        created_at=CREATED,
        updated_at=CREATED,
    )


ALICE, BOB, ADMIN = a_user("Alice"), a_user("Bob"), a_user("Root", Role.ADMIN)
