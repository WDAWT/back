"""Errors raised by the domain. The API turns them into HTTP responses in one place."""

from typing import ClassVar


class DomainError(Exception):
    """Base of every business error. `code` is part of the API contract, `message` is for humans."""

    code: ClassVar[str] = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidInputError(DomainError):
    code = "invalid_input"


class InvalidImageError(InvalidInputError):
    code = "invalid_image"


class ImageTooLargeError(InvalidInputError):
    code = "image_too_large"


class AuthenticationError(DomainError):
    code = "authentication_failed"


class ForbiddenError(DomainError):
    code = "forbidden"


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"
