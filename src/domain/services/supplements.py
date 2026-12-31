"""The program of each user: what they take, open to everyone and edited by its owner."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import DoseUnitInUseError, ForbiddenError, NotFoundError
from src.domain.model.default_image import check_default_image
from src.domain.model.image import ImageSlot, supplement_prefix
from src.domain.model.nutrition import Nutrition
from src.domain.model.restock_list import bought_again
from src.domain.model.stock import estimate_stock
from src.domain.model.supplement import (
    EVERY_DAY,
    Dose,
    DoseUnit,
    Supplement,
    SupplementChanges,
    Weekday,
)
from src.domain.model.user import Role, User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.images import ImageService


class SupplementService:
    def __init__(
        self, unit_of_work: Callable[[], UnitOfWork], images: ImageService, clock: Clock
    ) -> None:
        self._unit_of_work = unit_of_work
        self._images = images
        self._clock = clock

    async def of_user(self, user_id: UUID) -> list[Supplement]:
        async with self._unit_of_work() as work:
            if await work.users.get(user_id) is None:
                raise NotFoundError("User not found")
            return await work.supplements.of_owner(user_id)

    async def get(self, supplement_id: UUID) -> Supplement:
        async with self._unit_of_work() as work:
            supplement = await work.supplements.get(supplement_id)
        if supplement is None:
            raise NotFoundError("Supplement not found")
        return supplement

    async def create(
        self,
        owner: User,
        *,
        name: str,
        dose_amount: Decimal,
        dose_unit: DoseUnit,
        intakes_per_day: int,
        weekdays: tuple[Weekday, ...] = EVERY_DAY,
        description: str | None = None,
        purchase_url: str | None = None,
        affiliate_code: str | None = None,
        strength: str | None = None,
        timing: str | None = None,
        nutrition: Nutrition | None = None,
        default_image: str | None = None,
    ) -> Supplement:
        check_default_image(default_image)
        now = self._clock.now()
        supplement = Supplement(
            id=uuid4(),
            owner_id=owner.id,
            name=name,
            description=description,
            purchase_url=purchase_url,
            affiliate_code=affiliate_code,
            strength=strength,
            dose_unit=dose_unit,
            doses=(Dose(self._clock.today(), dose_amount, intakes_per_day, weekdays),),
            timing=timing,
            nutrition=nutrition,
            default_image=default_image,
            created_at=now,
            updated_at=now,
        ).cleaned()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started.
            await work.users.lock(owner.id)
            await work.supplements.add(supplement)
            await work.commit()
        return supplement

    async def update(
        self, user: User, supplement_id: UUID, **changes: Unpack[SupplementChanges]
    ) -> Supplement:
        async with self._unit_of_work() as work:
            supplement = await work.supplements.lock(supplement_id)
            check_owner(supplement, user)
            updated = replace(
                supplement.edited(changes, self._clock.today()), updated_at=self._clock.now()
            )
            if updated.dose_unit != supplement.dose_unit and (
                await work.restocks.of_supplement(supplement_id)
                or await work.meals.use_supplement(supplement_id)
            ):
                raise DoseUnitInUseError
            await work.supplements.update(updated)
            await forget_email(work, updated, user, self._clock.today())
            await work.commit()
        if updated.image_key != supplement.image_key:
            # A default image has just taken its place.
            await self._images.discard(supplement.image_key)
        return updated

    async def delete(self, user: User, supplement_id: UUID) -> None:
        supplement = await self.get(supplement_id)
        if Role.ADMIN not in user.roles:
            check_owner(supplement, user)
        async with self._unit_of_work() as work:
            # The owner first: no meal can change meanwhile.
            await work.users.lock(supplement.owner_id)
            await work.supplements.lock(supplement_id)
            await work.supplements.delete(supplement_id)
            await self._images.delete_all(supplement_prefix(supplement.owner_id, supplement_id))
            await work.commit()

    async def replace_image(self, user: User, supplement_id: UUID, content: bytes) -> str:
        """Returns the key of the new image."""
        # Refused now rather than after converting and sending the image.
        check_owner(await self.get(supplement_id), user)
        return await self._images.replace(
            ImageSlot.supplement(user.id, supplement_id),
            content,
            partial(self._save_image, user, supplement_id),
        )

    async def delete_image(self, user: User, supplement_id: UUID) -> None:
        """Back to the automatic image: also forgets the default one that was chosen."""
        await self._images.discard(await self._save_image(user, supplement_id, None))

    async def _save_image(self, user: User, supplement_id: UUID, key: str | None) -> str | None:
        """Returns the key it replaces."""
        async with self._unit_of_work() as work:
            supplement = await work.supplements.lock(supplement_id)
            check_owner(supplement, user)
            await work.supplements.update(
                replace(supplement, image_key=key, default_image=None, updated_at=self._clock.now())
            )
            await work.commit()
        return supplement.image_key


def check_owner(supplement: Supplement, user: User) -> None:
    if supplement.owner_id != user.id:
        raise ForbiddenError("This supplement belongs to someone else.")


async def forget_email(work: UnitOfWork, supplement: Supplement, owner: User, today: date) -> None:
    """Above the threshold of the restock e-mails, so that the next time deserves another one.

    As soon as it changes: the day after, it can already be back at the threshold.
    """
    if supplement.restock_emailed_at is None:
        return
    stock = estimate_stock(
        supplement.doses, await work.restocks.of_supplement(supplement.id), today
    )
    if bought_again([(supplement, stock)], owner.restock_email_days, today):
        await work.supplements.mark_emailed({supplement.id: None})
