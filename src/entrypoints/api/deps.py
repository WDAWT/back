"""What the routes ask for in their parameters: the services, and the user who is calling."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer

from src.container import Container
from src.domain.exceptions import ForbiddenError, InvalidAccessTokenError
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
