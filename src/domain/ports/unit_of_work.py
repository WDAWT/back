from abc import ABC, abstractmethod
from typing import Self


class UnitOfWork(ABC):
    """The transaction of a use case: everything it writes is saved together, or not at all.

        async with self._unit_of_work() as work:
            ...
            await work.commit()

    Leaving the block without `commit`, because of an error or an oversight, saves nothing.
    The repositories are attributes of the unit of work, so they all share its transaction.
    """

    @abstractmethod
    async def __aenter__(self) -> Self: ...

    @abstractmethod
    async def __aexit__(self, *error: object) -> None: ...

    @abstractmethod
    async def commit(self) -> None: ...
