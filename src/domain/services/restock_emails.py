"""Telling users by e-mail when it is time to buy more, at the threshold they chose."""

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Unpack
from uuid import UUID

from src.domain.exceptions import EmailNotVerifiedError, EmailQuotaReachedError, NotFoundError
from src.domain.model.restock_calendar import RestockCalendar
from src.domain.model.restock_email import (
    MAX_DAILY_RESTOCK_EMAILS,
    RestockEmail,
    RestockEmailChanges,
    RestockEmailSettings,
)
from src.domain.model.restock_list import (
    bought_again,
    check_threshold,
    restock_event,
    restock_list,
)
from src.domain.ports.clock import Clock
from src.domain.ports.mailer import EmailNotSentError, Mailer
from src.domain.ports.token_provider import TokenProvider
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.restock_calendars import read_restock_list
from src.domain.services.restocks import read_program

logger = logging.getLogger(__name__)


class RestockEmailService:
    def __init__(
        self,
        unit_of_work: Callable[[], UnitOfWork],
        tokens: TokenProvider,
        mailer: Mailer,
        clock: Clock,
        site_url: str,
    ) -> None:
        self._unit_of_work = unit_of_work
        self._tokens = tokens
        self._mailer = mailer
        self._clock = clock
        self._site_url = site_url.rstrip("/")

    async def settings(self, user_id: UUID) -> RestockEmailSettings:
        async with self._unit_of_work() as work:
            await work.snapshot()
            user = await work.users.get(user_id)
            if user is None:
                raise NotFoundError("User not found")
            items = await read_restock_list(work, user, self._clock.today())
            calendar = await work.restock_calendars.get(user_id)
        is_due = any(item.emailed_at is None for item in items)
        return RestockEmailSettings(
            enabled=user.restock_emails_enabled,
            threshold_days=user.restock_email_days,
            language=user.language,
            next_email_count=len(items) if is_due else 0,
            calendar=None
            if calendar is None
            else calendar.view(items, user.language, self._clock.now()),
        )

    async def update(
        self, user_id: UUID, **changes: Unpack[RestockEmailChanges]
    ) -> RestockEmailSettings:
        async with self._unit_of_work() as work:
            before = await work.users.lock(user_id)
            after = replace(
                before,
                restock_emails_enabled=changes.get("enabled", before.restock_emails_enabled),
                restock_email_days=changes.get("threshold_days", before.restock_email_days),
                language=changes.get("language", before.language),
                updated_at=self._clock.now(),
            )
            check_threshold(after.restock_email_days)
            if after.restock_emails_enabled and not before.restock_emails_enabled:
                if before.email_verified_at is None:
                    raise EmailNotVerifiedError
                await self._calendar_of(work, user_id)
                # A single e-mail says everything that is already below the threshold.
                supplements = await work.supplements.of_owner(user_id)
                await work.supplements.mark_emailed({each.id: None for each in supplements})
            await work.users.update(after)
            await work.commit()
        return await self.settings(user_id)

    async def change_address(self, user_id: UUID) -> RestockEmailSettings:
        """The former address of the calendar stops working at once."""
        async with self._unit_of_work() as work:
            calendar = await work.restock_calendars.lock(user_id)
            await work.restock_calendars.update(
                replace(calendar, token=self._tokens.create_secret_token(), read_at=None)
            )
            await work.commit()
        return await self.settings(user_id)

    async def run(self) -> int:
        """The daily job: sends the e-mails that are due, and returns their number.

        A supplement causes one e-mail each time it reaches the threshold, so running it again is
        harmless.
        """
        async with self._unit_of_work() as work:
            user_ids = await work.users.with_restock_emails()
        sent = 0
        for user_id in user_ids:
            try:
                sent += await self._tell(user_id)
            except NotFoundError:
                # Deleted since the list was read.
                continue
            except EmailQuotaReachedError as error:
                logger.info("No restock e-mail: %s", type(error).__name__)
            except EmailNotSentError as error:
                logger.error("Could not send a restock e-mail: %s", error)
            except Exception:
                # The others must not miss their e-mail because of this one.
                logger.exception("Could not check the stock of the user %s", user_id)
        logger.info("Restock e-mails sent: %d", sent)
        return sent

    async def _tell(self, user_id: UUID) -> bool:
        """Sends the e-mail of a user if it is due, and tells whether it was."""
        async with self._unit_of_work() as work:
            message = await self._prepare(work, user_id)
            await work.commit()
        if message is None:
            return False
        try:
            await self._mailer.send(message)
        except Exception:
            # As if nothing had been said: the e-mail leaves the next morning. The user first, as
            # always: their account can be disappearing.
            async with self._unit_of_work() as work:
                await work.users.lock(user_id)
                await work.supplements.mark_emailed(
                    {item.supplement.id: None for item in message.new}
                )
                await work.commit()
            raise
        return True

    async def _prepare(self, work: UnitOfWork, user_id: UUID) -> RestockEmail | None:
        """Notes what the e-mail says before it leaves, so that two servers never send it twice."""
        # Read again: the settings may have changed since the list of the users.
        user = await work.users.lock(user_id)
        if not user.restock_emails_enabled:
            return None
        now, today = self._clock.now(), self._clock.today()
        calendar = await self._calendar_of(work, user_id)
        program = await read_program(work, user_id, today)
        items = restock_list(program, user.restock_email_days, today)
        new = tuple(item for item in items if item.emailed_at is None)
        # The next time these reach the threshold, they deserve another e-mail.
        above = bought_again(program, user.restock_email_days, today)
        await work.supplements.mark_emailed(
            {supplement.id: None for supplement in above}
            | {item.supplement.id: now for item in new}
        )
        event = restock_event([replace(item, emailed_at=item.emailed_at or now) for item in items])
        if not new or event is None:
            return None
        if not await work.daily_emails.add_one(today, MAX_DAILY_RESTOCK_EMAILS):
            raise EmailQuotaReachedError
        return RestockEmail(
            to=user.email,
            username=user.username,
            language=user.language,
            threshold_days=user.restock_email_days,
            event=event,
            new=new,
            calendar_status=calendar.status(event, now),
            file_date=calendar.file_date,
            # After #, the browser keeps it to itself: no server ever logs it.
            calendar_url=f"{self._site_url}/calendar#token={calendar.token}",
            program_url=f"{self._site_url}/me",
            settings_url=f"{self._site_url}/settings#reminders",
        )

    async def _calendar_of(self, work: UnitOfWork, user_id: UUID) -> RestockCalendar:
        """Only after locking the user. Created once: it keeps its address while they are off."""
        calendar = await work.restock_calendars.get(user_id)
        if calendar is None:
            calendar = RestockCalendar(
                user_id=user_id,
                token=self._tokens.create_secret_token(),
                created_at=self._clock.now(),
            )
            await work.restock_calendars.add(calendar)
        return calendar
