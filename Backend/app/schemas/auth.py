import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.catalog import normalize_allergens

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DIET_ALIASES: dict[str, str] = {
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
    "vegetarian": "veg",
    "egg": "eggetarian",
}


def normalize_diet(value: Any) -> Any:
    """Normalize diet strings before Literal validation."""
    if isinstance(value, str):
        cleaned = value.strip().lower()
        return _DIET_ALIASES.get(cleaned, cleaned)
    return value


def normalize_email(value: Any) -> str:
    """Trim, lowercase, and validate basic email structure."""
    if not isinstance(value, str):
        raise ValueError("Email must be a string.")
    cleaned = value.strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("Invalid email address.")
    return cleaned


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    name: str = Field(min_length=1)
    city: str = Field(min_length=1)
    address: str = ""
    lat: float | None = None
    lng: float | None = None
    diet: DietType = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    budget: float = Field(default=500.0, gt=0)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, value: Any) -> str:
        return normalize_email(value)

    @field_validator("name", "city", mode="before")
    @classmethod
    def _strip_required(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value: Any) -> Any:
        return normalize_diet(value)

    @field_validator("allergens", mode="before")
    @classmethod
    def _normalize_allergens(cls, value: Any) -> list[str]:
        return normalize_allergens(value)


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, value: Any) -> str:
        return normalize_email(value)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    city: str | None = Field(default=None, min_length=1)
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    diet: DietType | None = None
    allergens: list[str] | None = None
    budget: float | None = Field(default=None, gt=0)

    @field_validator("name", "city", mode="before")
    @classmethod
    def _strip_optional(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value: Any) -> Any:
        if value is None:
            return None
        return normalize_diet(value)

    @field_validator("allergens", mode="before")
    @classmethod
    def _normalize_allergens(cls, value: Any) -> list[str] | None:
        if value is None:
            return None
        return normalize_allergens(value)


class EvalTokenRequest(BaseModel):
    diet: DietType = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", min_length=1)
    budget: float = Field(default=500.0, gt=0)
    address: str = ""
    lat: float | None = None
    lng: float | None = None

    @field_validator("city", mode="before")
    @classmethod
    def _strip_city(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value: Any) -> Any:
        return normalize_diet(value)

    @field_validator("allergens", mode="before")
    @classmethod
    def _normalize_allergens(cls, value: Any) -> list[str]:
        return normalize_allergens(value)


class UserProfileResponse(BaseModel):
    id: str
    email: str | None = None
    name: str
    city: str
    address: str
    lat: float
    lng: float
    diet: DietType
    allergens: list[str]
    budget: float


class TokenResponse(BaseModel):
    token: str
    user: UserProfileResponse


class EvalTokenResponse(BaseModel):
    token: str
