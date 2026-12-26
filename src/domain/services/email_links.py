"""What users do with a link received by e-mail: choosing a new password, confirming an address."""

import logging
from collections.abc import Callable
from dataclasses import replace
from uuid import UUID, uuid4

from src.domain.exceptions import (
    EmailQuotaReachedError,
    EmailVerifiedError,
    InvalidLinkError,
    NotFoundError,
    TooManyLinksError,
    WrongPasswordError,
)
from src.domain.model.email import MAX_DAILY_EMAILS, Email, EmailKind, Language
from src.domain.model.email_link import (
    DAY,
    HOUR,
    MANUAL_PREFIX,
    MAX_LINKS_A_DAY,
    MAX_LINKS_AN_HOUR,
    EmailLink,
    LinkPurpose,
)
from src.domain.model.user import User, check_password, clean_email, clean_username
from src.domain.ports.clock import Clock
from src.domain.ports.mailer import EmailNotSentError, Mailer
from src.domain.ports.password_hasher import PasswordHasher
from src.domain.ports.token_provider import TokenProvider
from src.domain.ports.unit_of_work import UnitOfWork

logger = logging.getLogger(__name__)


class EmailLinkService:
    """The methods that return an `Email` do not send it: the caller gives it to `deliver`, once
    the user has their answer.
    """

    def __init__(
        self,
        unit_of_work: Callable[[], UnitOfWork],
        passwords: PasswordHasher,
        tokens: TokenProvider,
        mailer: Mailer,
        clock: Clock,
        site_url: str,
    ) -> None:
        self._unit_of_work = unit_of_work
        self._passwords = passwords
        self._tokens = tokens
        self._mailer = mailer
        self._clock = clock
        self._site_url = site_url.rstrip("/")

    async def check_request(self, email: str) -> None:
        """Raises what can be said without looking for the account."""
        clean_email(email)
        async with self._unit_of_work() as work:
            if await work.daily_emails.count(self._clock.today()) >= MAX_DAILY_EMAILS:
                raise EmailQuotaReachedError

    async def send_link(self, email: str, purpose: LinkPurpose, language: Language) -> None:
        """Sends a link if the address has an account and the limits allow it.

        Tells nobody what happened: it would reveal who has an account. Call it after answering,
        because its duration would reveal it too.
        """
        email = clean_email(email)
        async with self._unit_of_work() as work:
            user = await work.users.get_by_email(email)
        if user is None:
            return
        try:
            async with self._unit_of_work() as work:
                # Read again: the account can have been deleted, or its address corrected.
                user = await work.users.lock(user.id)
                if user.email != email:
                    return
                message = await self._create_link(work, user, purpose, language)
                await work.commit()
        except (NotFoundError, TooManyLinksError, EmailQuotaReachedError) as error:
            logger.info("No e-mail %s: %s", purpose, type(error).__name__)
            return
        await self.deliver(message)

    async def reset_password(self, token: str, new: str) -> User:
        """Logs out every device. The link also proves that the address is right."""
        check_password(new)
        async with self._unit_of_work() as work:
            user = await self._use(work, token, LinkPurpose.PASSWORD_RESET)
            now = self._clock.now()
            proven_at = None if token.startswith(MANUAL_PREFIX) else now
            changed = replace(
                user,
                password_hash=await self._passwords.hash(new),
                email_verified_at=user.email_verified_at or proven_at,
                updated_at=now,
            )
            await work.users.update(changed)
            await work.email_links.revoke_all(user.id, LinkPurpose, now)
            await work.refresh_tokens.revoke_all(user.id, now)
            await work.commit()
        return changed

    async def announce_new_password(self, user: User, language: Language) -> None:
        """Warns the owner of the account, in case someone else changed the password.

        Only at a confirmed address: this e-mail tells how to take the account back, and a mistyped
        address belongs to a stranger.
        """
        if user.email_verified_at is None:
            return
        kind = EmailKind.PASSWORD_CHANGED
        async with self._unit_of_work() as work:
            if not await work.daily_emails.add_one(self._clock.today(), kind.daily_limit):
                logger.info("No e-mail %s: %s", kind, EmailQuotaReachedError.__name__)
                return
            await work.commit()
        await self.deliver(
            Email(kind, user.email, user.username, language, f"{self._site_url}/login")
        )

    async def request_verification(self, user_id: UUID, language: Language) -> Email:
        """Another link to confirm the address. Those already received keep working."""
        async with self._unit_of_work() as work:
            user = await work.users.lock(user_id)
            if user.email_verified_at is not None:
                raise EmailVerifiedError
            message = await self._create_link(work, user, LinkPurpose.EMAIL_VERIFICATION, language)
            await work.commit()
        return message

    async def correct_email(
        self, user_id: UUID, email: str, password: str, language: Language
    ) -> tuple[User, Email | None]:
        """Only while the address is not confirmed.

        Without a message when the limits allow no more links. The address changes all the same:
        until then, the links of this account would go to a stranger.
        """
        email = clean_email(email)
        async with self._unit_of_work() as work:
            user = await work.users.lock(user_id)
            if user.email_verified_at is not None:
                raise EmailVerifiedError
            if not await self._passwords.verify(password, user.password_hash):
                raise WrongPasswordError("The current password is wrong.")
            now = self._clock.now()
            corrected = replace(user, email=email, updated_at=now)
            await work.users.update(corrected)
            if email != user.email:
                await work.email_links.revoke_all(user_id, LinkPurpose, now)
            message: Email | None
            try:
                message = await self._create_link(
                    work, corrected, LinkPurpose.EMAIL_VERIFICATION, language
                )
            except TooManyLinksError, EmailQuotaReachedError:
                message = None
            await work.commit()
        return corrected, message

    async def verify_email(self, token: str) -> None:
        async with self._unit_of_work() as work:
            user = await self._use(work, token, LinkPurpose.EMAIL_VERIFICATION)
            now = self._clock.now()
            # Confirming cancels the other links of this kind, so this is always the first time.
            await work.users.update(replace(user, email_verified_at=now, updated_at=now))
            await work.email_links.revoke_all(user.id, [LinkPurpose.EMAIL_VERIFICATION], now)
            await work.commit()

    async def create_password_link(self, username: str) -> str:
        """Only for the command line: no route may call this. Sends nothing and is never refused,
        but counts among the links that this user can receive.
        """
        async with self._unit_of_work() as work:
            user = await work.users.get_by_username(clean_username(username))
        if user is None:
            raise NotFoundError("User not found")
        token = MANUAL_PREFIX + self._tokens.create_secret_token()
        async with self._unit_of_work() as work:
            await work.users.lock(user.id)
            url = await self._save_link(work, user.id, LinkPurpose.PASSWORD_RESET, token)
            await work.commit()
        return url

    async def deliver(self, message: Email) -> None:
        """A failure is only logged: the user has their answer, and can ask for another e-mail."""
        try:
            await self._mailer.send(message)
        except EmailNotSentError as error:
            logger.error("Could not send an e-mail %s: %s", message.kind, error)

    async def _create_link(
        self, work: UnitOfWork, user: User, purpose: LinkPurpose, language: Language
    ) -> Email:
        """Only after locking the user, and just before `commit`."""
        now = self._clock.now()
        if (
            await work.email_links.count_since(user.id, now - HOUR) >= MAX_LINKS_AN_HOUR
            or await work.email_links.count_since(user.id, now - DAY) >= MAX_LINKS_A_DAY
        ):
            raise TooManyLinksError
        kind = EmailKind(purpose)
        if not await work.daily_emails.add_one(self._clock.today(), kind.daily_limit):
            raise EmailQuotaReachedError
        token = self._tokens.create_secret_token()
        url = await self._save_link(work, user.id, purpose, token)
        username = None if user.email_verified_at is None else user.username
        return Email(kind, user.email, username, language, url)

    async def _save_link(
        self, work: UnitOfWork, user_id: UUID, purpose: LinkPurpose, token: str
    ) -> str:
        """Returns the address of the link."""
        now = self._clock.now()
        # They neither work nor count any more.
        await work.email_links.delete_until(user_id, now - DAY)
        await work.email_links.add(
            EmailLink(
                id=uuid4(),
                user_id=user_id,
                purpose=purpose,
                token_hash=self._tokens.hash_secret_token(token),
                created_at=now,
                expires_at=now + purpose.lifetime,
            )
        )
        # After #, the browser keeps it to itself: no server ever logs it.
        return f"{self._site_url}{purpose.page}#token={token}"

    async def _use(self, work: UnitOfWork, token: str, purpose: LinkPurpose) -> User:
        """Locks the owner of the link, then revokes it."""
        token_hash, now = self._tokens.hash_secret_token(token), self._clock.now()
        user_id = await work.email_links.find_user(token_hash, purpose, now)
        if user_id is None:
            raise InvalidLinkError
        try:
            user = await work.users.lock(user_id)
        except NotFoundError:
            raise InvalidLinkError from None
        # Another request can have used it while this one was waiting for the lock.
        if not await work.email_links.revoke(token_hash, now):
            raise InvalidLinkError
        return user
