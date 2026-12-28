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


class InvalidEmailError(InvalidInputError):
    code = "invalid_email"


class InvalidUsernameError(InvalidInputError):
    code = "invalid_username"


class InvalidPasswordError(InvalidInputError):
    code = "invalid_password"


class WrongPasswordError(InvalidInputError):
    """The current password, asked again to change it. Not a 401: the user is still logged in."""

    code = "wrong_password"


class InvalidLinkError(InvalidInputError):
    """Never says why, so as not to tell a forged link from an old one."""

    code = "invalid_link"

    def __init__(self) -> None:
        super().__init__("This link was already used, or is too old.")


class InvalidDoseError(InvalidInputError):
    code = "invalid_dose"


class InvalidPurchaseUrlError(InvalidInputError):
    code = "invalid_purchase_url"


class InvalidQuantityError(InvalidInputError):
    code = "invalid_quantity"


class InvalidThresholdError(InvalidInputError):
    """Of the restock e-mails."""

    code = "invalid_threshold"


class InvalidNutritionError(InvalidInputError):
    code = "invalid_nutrition"


class EmptyMealError(InvalidInputError):
    code = "empty_meal"

    def __init__(self) -> None:
        super().__init__("A meal needs at least one food or one supplement.")


class EmptyDayError(InvalidInputError):
    code = "empty_day"

    def __init__(self) -> None:
        super().__init__("A day needs at least one meal.")


class MissingWorkoutError(InvalidInputError):
    code = "missing_workout"

    def __init__(self) -> None:
        super().__init__("A day of this kind needs a workout.")


class RepeatedMealError(InvalidInputError):
    code = "repeated_meal"

    def __init__(self) -> None:
        super().__init__("The same meal is there twice at the same time.")


class EmptyWorkoutError(InvalidInputError):
    code = "empty_workout"

    def __init__(self) -> None:
        super().__init__("A workout needs at least one task.")


class InvalidTaskError(InvalidInputError):
    """Of a workout. Says which one, because a workout is saved with all its tasks at once."""

    code = "invalid_task"

    def __init__(self, number: int, reason: str) -> None:
        super().__init__(f"Task {number}. {reason}")


class EmptyWorkoutLogError(InvalidInputError):
    code = "empty_workout_log"

    def __init__(self) -> None:
        super().__init__("Nothing was done: a validated workout needs at least one set.")


class FutureWorkoutError(InvalidInputError):
    code = "future_workout"

    def __init__(self) -> None:
        super().__init__("A workout cannot be validated for a day to come.")


class NothingToDrawError(InvalidInputError):
    """Of a chart. 100 kg at the squat and 8 kg at the curl do not add up."""

    code = "nothing_to_draw"

    def __init__(self) -> None:
        super().__init__("Choose at least one exercise or one muscle for this indicator.")


class EmptyHealthEntryError(InvalidInputError):
    code = "empty_health_entry"

    def __init__(self) -> None:
        super().__init__("A health entry needs at least one answer.")


class HealthPeriodClosedError(InvalidInputError):
    code = "health_period_closed"

    def __init__(self) -> None:
        super().__init__("This day or this week cannot be filled in, or not any more.")


class FuturePurchaseError(InvalidInputError):
    code = "future_purchase"

    def __init__(self) -> None:
        super().__init__("The purchase date cannot be in the future.")


class InvalidImageError(InvalidInputError):
    code = "invalid_image"


class ImageTooLargeError(InvalidInputError):
    code = "image_too_large"


class AuthenticationError(DomainError):
    code = "authentication_failed"


class WrongCredentialsError(AuthenticationError):
    """Never says which of the two is wrong, so as not to reveal who has an account."""

    code = "wrong_credentials"

    def __init__(self) -> None:
        super().__init__("The e-mail address or the password is wrong.")


class InvalidAccessTokenError(AuthenticationError):
    code = "invalid_access_token"


class InvalidRefreshTokenError(AuthenticationError):
    code = "invalid_refresh_token"


class ForbiddenError(DomainError):
    code = "forbidden"


class HealthPrivateError(ForbiddenError):
    code = "health_private"

    def __init__(self) -> None:
        super().__init__("This member keeps their health entries private.")


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class EmailTakenError(ConflictError):
    code = "email_taken"

    def __init__(self) -> None:
        super().__init__("This e-mail address is already used.")


class UsernameTakenError(ConflictError):
    code = "username_taken"

    def __init__(self) -> None:
        super().__init__("This username is already used.")


class EmailVerifiedError(ConflictError):
    code = "email_verified"

    def __init__(self) -> None:
        super().__init__("This e-mail address is already confirmed.")


class EmailNotVerifiedError(ConflictError):
    code = "email_not_verified"

    def __init__(self) -> None:
        super().__init__("Confirm your e-mail address first.")


class FeedbackLockedError(ConflictError):
    code = "feedback_locked"

    def __init__(self) -> None:
        super().__init__("An admin has taken up this post: it cannot change any more.")


class VotesClosedError(ConflictError):
    code = "votes_closed"

    def __init__(self) -> None:
        super().__init__("The votes are closed: this post is done, or declined.")


class HealthEntryExistsError(ConflictError):
    code = "health_entry_exists"

    def __init__(self) -> None:
        super().__init__("You have already filled in this day or this week.")


class ExerciseExistsError(ConflictError):
    code = "exercise_exists"

    def __init__(self) -> None:
        super().__init__("You already have an exercise with this name.")


class ExerciseInUseError(ConflictError):
    code = "exercise_in_use"

    def __init__(self) -> None:
        super().__init__("This exercise is in a workout: remove it from there first.")


class DoseUnitInUseError(ConflictError):
    code = "dose_unit_in_use"

    def __init__(self) -> None:
        super().__init__(
            "The unit cannot change any more: the restocks or the meals are counted in it."
        )


class FoodUnitInUseError(ConflictError):
    code = "food_unit_in_use"

    def __init__(self) -> None:
        super().__init__("The unit cannot change any more: the meals are counted in it.")


class TooManyRequestsError(DomainError):
    code = "too_many_requests"


class TooManyLinksError(TooManyRequestsError):
    code = "too_many_links"

    def __init__(self) -> None:
        super().__init__("This account has received enough links for now. Try again later.")


class EmailQuotaReachedError(TooManyRequestsError):
    """Concerns the whole site, not the one who asks."""

    code = "email_quota_reached"

    def __init__(self) -> None:
        super().__init__("The site cannot send any more e-mails today. Try again tomorrow.")
