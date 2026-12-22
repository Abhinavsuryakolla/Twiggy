from typing import Any


class TwiggyError(Exception):
    """Base domain exception mapped to structured JSON HTTP error responses."""

    status_code: int = 400
    error_code: str = "TWIGGY_ERROR"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.message = message
        self.details = details


class UnauthorizedError(TwiggyError):
    status_code = 401
    error_code = "UNAUTHORIZED"


class ForbiddenError(TwiggyError):
    status_code = 403
    error_code = "FORBIDDEN"


class NotFoundError(TwiggyError):
    status_code = 404
    error_code = "NOT_FOUND"


class ConflictError(TwiggyError):
    status_code = 409
    error_code = "CONFLICT"


class ValidationDomainError(TwiggyError):
    status_code = 400
    error_code = "VALIDATION_ERROR"


class AllergenViolationError(TwiggyError):
    status_code = 400
    error_code = "ALLERGEN_VIOLATION"


class DietViolationError(TwiggyError):
    status_code = 400
    error_code = "DIET_VIOLATION"


class RestaurantClosedError(TwiggyError):
    status_code = 400
    error_code = "RESTAURANT_CLOSED"


class HighValueConfirmationRequiredError(TwiggyError):
    status_code = 400
    error_code = "HIGH_VALUE_CONFIRMATION_REQUIRED"


class ConfirmationError(TwiggyError):
    status_code = 400
    error_code = "CONFIRMATION_ERROR"
