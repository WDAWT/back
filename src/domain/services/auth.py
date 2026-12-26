"""Creating an account, logging in, staying logged in and changing the password."""

from collections.abc import Callable
from dataclasses import replace
from uuid import UUID, uuid4

from src.domain.exceptions import (
    InvalidAccessTokenError,
    InvalidRefreshTokenError,
    NotFoundError,
    WrongCredentialsError,
    WrongPasswordError,
)
from src.domain.model.email_link import LinkPurpose
from src.domain.model.token import (
    ACCESS_TOKEN_LIFETIME,
    REFRESH_TOKEN_LIFETIME,
    RefreshToken,
    Tokens,
)
from src.domain.model.user import Role, User, check_password, clean_email, clean_username
from src.domain.ports.clock import Clock
from src.domain.ports.password_hasher import PasswordHasher
from src.domain.ports.token_provider import TokenProvider
from src.domain.ports.unit_of_work import UnitOfWork


class AuthService:
    def __init__(
        self,
        unit_of_work: Callable[[], UnitOfWork],
        passwords: PasswordHasher,
        tokens: TokenProvider,
        clock: Clock,
    ) -> None:
        self._unit_of_work = unit_of_work
        self._passwords = passwords
        self._tokens = tokens
        self._clock = clock

    async def register(self, email: str, username: str, password: str) -> Tokens:
        user = await self._new_user(email, username, password, Role.USER)
        async with self._unit_of_work() as work:
            await work.users.add(user)
            tokens = await self._open_session(work, user.id)
            await work.commit()
        return tokens

    async def create_admin(self, email: str, username: str, password: str) -> User:
        """Only for the command line: no route may call this."""
        user = await self._new_user(email, username, password, Role.USER, Role.ADMIN)
        async with self._unit_of_work() as work:
            await work.users.add(user)
            await work.commit()
        return user

    async def login(self, email: str, password: str) -> Tokens:
        email = clean_email(email)
        async with self._unit_of_work() as work:
            user = await work.users.get_by_email(email)
        if user is None:
            # Takes the time of a real check: the delay must not reveal who has an account.
            await self._passwords.hash(password)
            raise WrongCredentialsError
        if not await self._passwords.verify(password, user.password_hash):
            raise WrongCredentialsError
        async with self._unit_of_work() as work:
            try:
                current = await work.users.lock(user.id)
            except NotFoundError:
                raise WrongCredentialsError from None
            # The check takes a while, and the password can have changed meanwhile. This session
            # would then survive, although every device was logged out.
            if current.password_hash != user.password_hash:
                raise WrongCredentialsError
            tokens = await self._open_session(work, user.id)
            await work.commit()
        return tokens

    async def refresh(self, refresh_token: str) -> Tokens:
        """Exchanges a refresh token for new tokens. It cannot be used again."""
        token_hash, now = self._tokens.hash_secret_token(refresh_token), self._clock.now()
        over = InvalidRefreshTokenError("This session is over. Log in again.")
        async with self._unit_of_work() as work:
            user_id = await work.refresh_tokens.find_user(token_hash, now)
            if user_id is None:
                raise over
            # A change of password that logs out every device also locks the user. It is therefore
            # either finished, and this token is revoked, or it will see the new one.
            try:
                await work.users.lock(user_id)
            except NotFoundError:
                raise over from None
            if not await work.refresh_tokens.revoke(token_hash, now):
                raise over
            tokens = await self._open_session(work, user_id)
            await work.commit()
        return tokens

    async def logout(self, refresh_token: str) -> None:
        """Does nothing if the session is already over."""
        async with self._unit_of_work() as work:
            await work.refresh_tokens.revoke(
                self._tokens.hash_secret_token(refresh_token), self._clock.now()
            )
            await work.commit()

    async def change_password(self, user_id: UUID, current: str, new: str) -> Tokens:
        """Logs out every device, and returns new tokens for the one that made the change."""
        check_password(new)
        async with self._unit_of_work() as work:
            user = await work.users.lock(user_id)
            if not await self._passwords.verify(current, user.password_hash):
                raise WrongPasswordError("The current password is wrong.")
            now = self._clock.now()
            password_hash = await self._passwords.hash(new)
            await work.users.update(replace(user, password_hash=password_hash, updated_at=now))
            # Someone else may have asked for a link.
            await work.email_links.revoke_all(user_id, [LinkPurpose.PASSWORD_RESET], now)
            await work.refresh_tokens.revoke_all(user_id, now)
            tokens = await self._open_session(work, user_id)
            await work.commit()
        return tokens

    async def authenticate(self, access_token: str) -> User:
        """Reads the user again each time, so that losing a role takes effect immediately."""
        user_id = self._tokens.read_access_token(access_token, self._clock.now())
        if user_id is not None:
            async with self._unit_of_work() as work:
                user = await work.users.get(user_id)
            if user is not None:
                return user
        raise InvalidAccessTokenError("The access token is invalid or expired.")

    async def _new_user(self, email: str, username: str, password: str, *roles: Role) -> User:
        email, username = clean_email(email), clean_username(username)
        check_password(password)
        now = self._clock.now()
        return User(
            id=uuid4(),
            email=email,
            username=username,
            password_hash=await self._passwords.hash(password),
            roles=frozenset(roles),
            created_at=now,
            updated_at=now,
        )

    async def _open_session(self, work: UnitOfWork, user_id: UUID) -> Tokens:
        """Only after locking the user, or adding them."""
        now = self._clock.now()
        refresh_token = self._tokens.create_secret_token()
        await work.refresh_tokens.delete_expired(user_id, now)
        await work.refresh_tokens.add(
            RefreshToken(
                id=uuid4(),
                user_id=user_id,
                token_hash=self._tokens.hash_secret_token(refresh_token),
                created_at=now,
                expires_at=now + REFRESH_TOKEN_LIFETIME,
            )
        )
        return Tokens(
            access=self._tokens.create_access_token(user_id, now + ACCESS_TOKEN_LIFETIME),
            refresh=refresh_token,
        )
