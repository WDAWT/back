"""What users buy, and what they should have left. Only the owner of a supplement sees it."""

from collections import defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from src.domain.exceptions import NotFoundError
from src.domain.model.restock import Restock
from src.domain.model.stock import Stock, estimate_stock
from src.domain.model.supplement import Supplement
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.supplements import check_owner, forget_email


async def read_program(
    work: UnitOfWork, user_id: UUID, today: date
) -> list[tuple[Supplement, Stock | None]]:
    purchases: defaultdict[UUID, list[Restock]] = defaultdict(list)
    supplements = await work.supplements.of_owner(user_id)
    for restock in await work.restocks.of_owner(user_id):
        purchases[restock.supplement_id].append(restock)
    return [
        (supplement, estimate_stock(supplement.doses, purchases[supplement.id], today))
        for supplement in supplements
    ]


class RestockService:
    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def program(self, user: User) -> list[tuple[Supplement, Stock | None]]:
        """The supplements of a user, each with its stock if it was bought at least once."""
        async with self._unit_of_work() as work:
            return await read_program(work, user.id, self._clock.today())

    async def history(self, user: User, supplement_id: UUID) -> list[Restock]:
        async with self._unit_of_work() as work:
            await self._check_access(work, supplement_id, user)
            return await work.restocks.of_supplement(supplement_id)

    async def create(
        self, user: User, supplement_id: UUID, *, purchased_on: date, quantity: Decimal
    ) -> Restock:
        restock = Restock(
            id=uuid4(),
            supplement_id=supplement_id,
            purchased_on=purchased_on,
            quantity=quantity,
            created_at=self._clock.now(),
        )
        async with self._unit_of_work() as work:
            # The lock also keeps the unit from changing before this quantity is saved.
            supplement = await work.supplements.lock(supplement_id)
            check_owner(supplement, user)
            restock.check(self._clock.today())
            await work.restocks.add(restock)
            await forget_email(work, supplement, user, self._clock.today())
            await work.commit()
        return restock

    async def delete(self, user: User, restock_id: UUID) -> None:
        async with self._unit_of_work() as work:
            restock = await work.restocks.lock(restock_id)
            await self._check_access(work, restock.supplement_id, user)
            await work.restocks.delete(restock_id)
            await work.commit()

    async def _check_access(self, work: UnitOfWork, supplement_id: UUID, user: User) -> None:
        supplement = await work.supplements.get(supplement_id)
        if supplement is None:
            raise NotFoundError("Supplement not found")
        check_owner(supplement, user)
