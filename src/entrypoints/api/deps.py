"""What the routes ask for in their parameters: services, the user who is calling, a page."""

from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import OAuth2PasswordBearer

from src.container import Container
from src.domain.exceptions import ForbiddenError, InvalidAccessTokenError
from src.domain.model.chart import Period
from src.domain.model.user import Role, User

access_token = OAuth2PasswordBearer(
    # Where the Authorize button of Swagger sends its form.
    tokenUrl="api/v1/auth/token",
    description="Enter your e-mail address as the username. Leave the client fields empty.",
    auto_error=False,
)


async def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


Services = Annotated[Container, Depends(get_container)]


async def get_current_user(
    services: Services, token: Annotated[str | None, Depends(access_token)]
) -> User:
    if token is None:
        raise InvalidAccessTokenError("Log in first.")
    return await services.auth.authenticate(token)


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_admin(user: CurrentUser) -> User:
    if Role.ADMIN not in user.roles:
        raise ForbiddenError("Only an admin can do this.")
    return user


Admin = Annotated[User, Depends(get_admin)]

PagePeriod = Annotated[
    Period, Query(description="That of the page, for the charts that have none of their own")
]
Limit = Annotated[int, Query(ge=1, le=100, description="Number of items to return")]
# PostgreSQL refuses the numbers it cannot store: without a maximum, they would be an error 500.
Offset = Annotated[int, Query(ge=0, le=1_000_000, description="Number of items to skip")]
