"""What several unit tests need. Nothing changes the people, so they can be shared."""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from src.domain.model.food import Food, FoodUnit
from src.domain.model.meal import Meal, MealFood, MealSupplement
from src.domain.model.nutrition import Nutrition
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


def from_the_catalogue(
    name: str, name_en: str, *, energy: str, carbs: str, protein: str, fiber: str, fat: str
) -> Food:
    return Food(
        id=uuid4(),
        ciqual_code=name[:10],
        name=name,
        name_en=name_en,
        unit=FoodUnit.GRAM,
        nutrition=Nutrition(
            energy_kcal=Decimal(energy),
            carbs=Decimal(carbs),
            protein=Decimal(protein),
            fiber=Decimal(fiber),
            fat=Decimal(fat),
        ),
        created_at=CREATED,
        updated_at=CREATED,
    )


# The real values of the catalogue.
RICE = from_the_catalogue(
    "Riz blanc, cuit, sans sel ajouté",
    "Rice, white, cooked, no added salt",
    **{"energy": "155", "carbs": "33.2", "protein": "3.31", "fiber": "1.4", "fat": "0.7"},
)
CHICKEN = from_the_catalogue(
    "Poulet, filet sans peau grillé/poêlé, bio",
    "Chicken, breast, without skin, grilled/pan-fried, organic",
    **{"energy": "144", "carbs": "0", "protein": "31.1", "fiber": "0", "fat": "1.8"},
)
GREEN_BEANS = from_the_catalogue(
    "Haricot vert, cuit",
    "French bean, cooked",
    **{"energy": "29.4", "carbs": "3", "protein": "2", "fiber": "4", "fat": "0.17"},
)


def a_meal(
    owner: User,
    name: str = "Lunch",
    *,
    foods: Sequence[tuple[Food, int]] = (),
    supplements: Sequence[tuple[Supplement, int]] = (),
) -> Meal:
    return Meal(
        id=uuid4(),
        owner_id=owner.id,
        name=name,
        foods=tuple(MealFood(food, Decimal(quantity)) for food, quantity in foods),
        supplements=tuple(
            MealSupplement.of(supplement, Decimal(quantity)) for supplement, quantity in supplements
        ),
        created_at=CREATED,
        updated_at=CREATED,
    )
