from pydantic import BaseModel, Field, field_validator
from typing import Literal, Optional

class PreferencesUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    allergies: list[str] = Field(default_factory=list, max_length=30)
    diet: str = Field(default="No restriction", max_length=40)
    status: Optional[str] = Field(default=None, max_length=40)
    notes: str = Field(default="", max_length=2000)
    cuisine_preferences: list[str] = Field(default_factory=list)
    favorite_dishes: list[str] = Field(default_factory=list)
    disliked_ingredients: list[str] = Field(default_factory=list)
    budget_min: float | None = Field(default=None, ge=0)
    budget_max: float | None = Field(default=None, ge=0)
    spice_level: int = Field(default=1, ge=0, le=5)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank")
        return normalized

class OrderCreate(BaseModel):
    customer_id: int | None = Field(default=None, ge=1)
    item_id: int
    quantity: int = Field(default=1, ge=1, le=50)

class ChatTurn(BaseModel):
    role: Literal["guest", "gasto"]
    content: str = Field(min_length=1, max_length=1000)

class ChatRequest(BaseModel):
    customer_id: int | None = Field(default=None, ge=1)
    message: str = Field(min_length=1, max_length=1000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)

class GuestRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=180, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank")
        return normalized

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=180, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

class RatingUpdate(BaseModel):
    rating: int = Field(ge=1, le=5)
