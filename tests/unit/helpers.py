"""What several unit tests need. Nothing changes the people, so they can be shared."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from src.domain.model.supplement import Dose, DoseUnit, Supplement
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


def a_supplement(owner: User, name: str = "Magnésium") -> Supplement:
    """One capsule a day."""
    return Supplement(
        id=uuid4(),
        owner_id=owner.id,
        name=name,
        dose_unit=DoseUnit.CAPSULE,
        doses=(Dose(CREATED.date(), Decimal(1), intakes_per_day=1, days_per_week=7),),
        created_at=CREATED,
        updated_at=CREATED,
    )
