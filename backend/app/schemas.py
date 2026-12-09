from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Literal, Optional
from datetime import date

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

class OrderStatusUpdate(BaseModel):
    status: Literal["Placed", "Preparing", "Ready", "Completed", "Cancelled"]

class MenuItemWrite(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    category: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=2000)
    ingredients: list[str] = Field(default_factory=list, max_length=100)
    allergens: list[str] = Field(default_factory=list, max_length=50)
    diet_tags: list[str] = Field(default_factory=list, max_length=30)
    price: float = Field(gt=0)
    available: bool = True
    cuisine: str = Field(default="Unknown", max_length=80)
    spice_level: int = Field(default=0, ge=0, le=5)
    allergen_info_complete: bool = False
    calories: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name", "category")
    @classmethod
    def normalize_menu_labels(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank")
        return normalized

    @model_validator(mode="after")
    def reviewed_allergens_need_ingredients(self):
        if self.allergen_info_complete and not any(part.strip() for part in self.ingredients):
            raise ValueError("List ingredients before marking allergen information reviewed")
        return self

class ChatTurn(BaseModel):
    role: Literal["guest", "gasto"]
    content: str = Field(min_length=1, max_length=1000)

class ChatRequest(BaseModel):
    customer_id: int | None = Field(default=None, ge=1)
    assistant_mode: Literal["dining", "restaurant"] = "dining"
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

class InventoryItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    unit: str = Field(min_length=1, max_length=30)
    low_stock_threshold: float = Field(default=0, ge=0, allow_inf_nan=False)
    starting_quantity: float = Field(default=0, ge=0, allow_inf_nan=False)
    unit_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("name", "unit")
    @classmethod
    def normalize_inventory_labels(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank")
        return normalized

class InventoryItemUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    unit: str = Field(min_length=1, max_length=30)
    low_stock_threshold: float = Field(ge=0, allow_inf_nan=False)
    is_active: bool = True
    unit_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("name", "unit")
    @classmethod
    def normalize_inventory_labels(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank")
        return normalized

class RecipeIngredientWrite(BaseModel):
    inventory_item_id: int = Field(ge=1)
    quantity_per_serving: float = Field(gt=0, allow_inf_nan=False)

class MenuRecipeWrite(BaseModel):
    ingredients: list[RecipeIngredientWrite] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_inventory_items(self) -> "MenuRecipeWrite":
        ids = [ingredient.inventory_item_id for ingredient in self.ingredients]
        if len(ids) != len(set(ids)):
            raise ValueError("Each inventory item can appear only once in a recipe.")
        return self

class StockMovementWrite(BaseModel):
    delta: float = Field(ne=0, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=240)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("A movement reason is required")
        return normalized

class ExpenseWrite(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, allow_inf_nan=False)
    incurred_on: date
    notes: str = Field(default="", max_length=2000)

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("A category is required")
        return normalized

class StaffCreate(BaseModel):
    email: str = Field(min_length=3, max_length=180, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    job_title: str = Field(default="", max_length=80)
    staff_role: Literal["manager", "chef", "server", "cashier"] = "server"

    @field_validator("email", mode="before")
    @classmethod
    def normalize_staff_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("full_name")
    @classmethod
    def normalize_staff_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("A staff name is required")
        return normalized

class StaffUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    job_title: str = Field(default="", max_length=80)
    staff_role: Literal["manager", "chef", "server", "cashier"]
    is_active: bool

    @field_validator("full_name")
    @classmethod
    def normalize_staff_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("A staff name is required")
        return normalized

class RestaurantSettingsWrite(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    address: str = Field(default="", max_length=240)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=180)
    currency: str = Field(default="KZT", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="Asia/Almaty", max_length=60)
    opening_hours: str = Field(default="", max_length=2000)
    brand_start: str = Field(default="#173d37", pattern=r"^#[0-9a-fA-F]{6}$")
    brand_end: str = Field(default="#547f55", pattern=r"^#[0-9a-fA-F]{6}$")
    brand_accent: str = Field(default="#b97842", pattern=r"^#[0-9a-fA-F]{6}$")

    @field_validator("name")
    @classmethod
    def normalize_restaurant_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Restaurant name must not be blank")
        return normalized
