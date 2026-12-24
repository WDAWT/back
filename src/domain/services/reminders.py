"""Warning users one week before they run out of a supplement."""

import logging
from collections.abc import Callable
from uuid import UUID

from src.domain.exceptions import NotFoundError
from src.domain.model.notification import restock_reminder
from src.domain.model.stock import estimate_stock
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)


class ReminderService:
    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def run(self) -> int:
        """The daily job: creates the reminders that are due, and returns their number.

        Each restock gets one reminder only, so running it again is harmless.
        """
        async with self._unit_of_work() as work:
            supplements = await work.supplements.with_reminders()
        created = 0
        for supplement in supplements:
            try:
                created += await self._remind(supplement.owner_id, supplement.id)
            except NotFoundError:
                # Deleted since the list was read.
                continue
            except Exception:
                # The others must not miss their reminder because of this one.
                logger.exception("Could not check the supplement %s", supplement.id)
        logger.info("Restock reminders created: %d", created)
        return created

    async def _remind(self, owner_id: UUID, supplement_id: UUID) -> bool:
        """Creates the reminder of a supplement, and tells whether it was due."""
        async with self._unit_of_work() as work:
            # In the same order as when an account is deleted: otherwise, the two could wait for
            # each other. Both are read again, because they may have changed since the list.
            owner = await work.users.lock(owner_id)
            supplement = await work.supplements.lock(supplement_id)
            restocks = await work.restocks.of_supplement(supplement_id)
            today = self._clock.today()
            stock = estimate_stock(supplement.doses, restocks, today)
            if not owner.restock_reminders_enabled or stock is None:
                return False
            if not stock.needs_reminder(today):
                return False
            now = self._clock.now()
            last = max(restocks, key=lambda restock: restock.created_at)
            if not await work.restocks.mark_reminded(last.id, now):
                return False
            await work.notifications.add(restock_reminder(supplement, stock, now))
            await work.commit()
        return True
