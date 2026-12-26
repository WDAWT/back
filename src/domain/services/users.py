"""Browsing the profiles, and managing your own."""

from collections.abc import Callable
from dataclasses import replace
from typing import Unpack
from uuid import UUID

from src.domain.exceptions import NotFoundError
from src.domain.model.feedback import AUTHOR_DELETES
from src.domain.model.image import ImageSlot, user_prefix
from src.domain.model.page import Page
from src.domain.model.user import Profile, ProfileChanges, User, clean_username
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.images import ImageService


class _Changes(ProfileChanges, total=False):
    avatar_key: str | None
    background_key: str | None


class UserService:
    def __init__(
        self, unit_of_work: Callable[[], UnitOfWork], images: ImageService, clock: Clock
    ) -> None:
        self._unit_of_work = unit_of_work
        self._images = images
        self._clock = clock

    async def browse(self, limit: int, offset: int) -> Page[Profile]:
        """Sorted by username. `offset` is the number of users to skip."""
        async with self._unit_of_work() as work:
            return await work.users.page(limit, offset)

    async def get(self, user_id: UUID) -> User:
        async with self._unit_of_work() as work:
            user = await work.users.get(user_id)
        if user is None:
            raise NotFoundError("User not found")
        return user

    async def profile(self, user_id: UUID) -> Profile:
        async with self._unit_of_work() as work:
            profile = await work.users.profile(user_id)
        if profile is None:
            raise NotFoundError("User not found")
        return profile

    async def update(self, user_id: UUID, **changes: Unpack[ProfileChanges]) -> User:
        if "username" in changes:
            changes["username"] = clean_username(changes["username"])
        _, user = await self._change(user_id, **changes)
        return user

    async def replace_avatar(self, user_id: UUID, content: bytes) -> str:
        """Returns the key of the new image."""

        async def save(key: str) -> str | None:
            before, _ = await self._change(user_id, avatar_key=key)
            return before.avatar_key

        return await self._images.replace(ImageSlot.avatar(user_id), content, save)

    async def delete_avatar(self, user_id: UUID) -> None:
        before, _ = await self._change(user_id, avatar_key=None)
        await self._images.discard(before.avatar_key)

    async def replace_background(self, user_id: UUID, content: bytes) -> str:
        """Returns the key of the new image."""

        async def save(key: str) -> str | None:
            before, _ = await self._change(user_id, background_key=key)
            return before.background_key

        return await self._images.replace(ImageSlot.background(user_id), content, save)

    async def delete_background(self, user_id: UUID) -> None:
        before, _ = await self._change(user_id, background_key=None)
        await self._images.discard(before.background_key)

    async def delete(self, user_id: UUID) -> None:
        """Deletes the account, everything that depends on it, and its images.

        Only the ideas and the bugs that an admin has taken up stay.
        """
        async with self._unit_of_work() as work:
            await work.users.lock(user_id)
            # The sessions first. If one is being renewed at the same time, the two requests would
            # otherwise wait for each other, and the database would cancel one of them.
            await work.refresh_tokens.revoke_all(user_id, self._clock.now())
            # The others stay without a name: someone works on them, or has.
            await work.feedback.delete_all(user_id, AUTHOR_DELETES)
            await work.users.delete(user_id)
            await self._images.delete_all(user_prefix(user_id))
            await work.commit()

    async def _change(self, user_id: UUID, **changes: Unpack[_Changes]) -> tuple[User, User]:
        """Returns the user before and after the change."""
        async with self._unit_of_work() as work:
            before = await work.users.lock(user_id)
            after = replace(before, **changes, updated_at=self._clock.now())
            await work.users.update(after)
            await work.commit()
        return before, after
