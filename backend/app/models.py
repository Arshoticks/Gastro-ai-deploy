from sqlalchemy import String, Integer, Float, Date, DateTime, ForeignKey, Text, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import date, datetime, timezone
from .database import Base

class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="Guest")
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(40), default="Regular")
    allergies: Mapped[str] = mapped_column(Text, default="")  # comma-separated demo field
    diet: Mapped[str] = mapped_column(String(40), default="No restriction")
    notes: Mapped[str] = mapped_column(Text, default="")
    cuisine_preferences: Mapped[str] = mapped_column(Text, default="")
    favorite_dishes: Mapped[str] = mapped_column(Text, default="")
    disliked_ingredients: Mapped[str] = mapped_column(Text, default="")
    budget_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    budget_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    spice_level: Mapped[int] = mapped_column(Integer, default=1)
    orders = relationship("Order", back_populates="customer")

class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), default="guest")
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    customer: Mapped[Customer | None] = relationship()
    staff_profile: Mapped["StaffProfile | None"] = relationship(back_populates="account", uselist=False)

class MenuItem(Base):
    __tablename__ = "menu_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(140))
    category: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text, default="")
    ingredients: Mapped[str] = mapped_column(Text)
    allergens: Mapped[str] = mapped_column(Text, default="")
    diet_tags: Mapped[str] = mapped_column(String(180), default="")
    price: Mapped[float] = mapped_column(Float)
    available: Mapped[int] = mapped_column(Integer, default=1)
    cuisine: Mapped[str] = mapped_column(String(80), default="Unknown")
    spice_level: Mapped[int] = mapped_column(Integer, default=0)
    allergen_info_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    image_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    calories: Mapped[int | None] = mapped_column(Integer, nullable=True)

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    item_id: Mapped[int | None] = mapped_column(ForeignKey("menu_items.id"), nullable=True)
    item_name: Mapped[str] = mapped_column(String(140))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    total: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(40), default="Completed")
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    customer = relationship("Customer", back_populates="orders")

class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(140))
    unit: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[float] = mapped_column(Float, default=0)
    low_stock_threshold: Mapped[float] = mapped_column(Float, default=0)
    unit_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    movements: Mapped[list["StockMovement"]] = relationship(back_populates="item")

class MenuRecipeIngredient(Base):
    __tablename__ = "menu_recipe_ingredients"
    __table_args__ = (
        UniqueConstraint("menu_item_id", "inventory_item_id", name="uq_recipe_menu_inventory"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    menu_item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"))
    inventory_item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"))
    quantity_per_serving: Mapped[float] = mapped_column(Float)
    menu_item: Mapped[MenuItem] = relationship()
    inventory_item: Mapped[InventoryItem] = relationship()

class StockMovement(Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"))
    delta: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(240))
    created_by_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    item: Mapped[InventoryItem] = relationship(back_populates="movements")

class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    category: Mapped[str] = mapped_column(String(80))
    amount: Mapped[float] = mapped_column(Float)
    incurred_on: Mapped[date] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    is_void: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class StaffProfile(Base):
    __tablename__ = "staff_profiles"
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    job_title: Mapped[str] = mapped_column(String(80), default="")
    staff_role: Mapped[str] = mapped_column(String(30), default="server")
    account: Mapped[Account] = relationship(back_populates="staff_profile")

class RestaurantSettings(Base):
    __tablename__ = "restaurant_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(140), default="")
    address: Mapped[str] = mapped_column(String(240), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(180), default="")
    currency: Mapped[str] = mapped_column(String(3), default="KZT")
    timezone: Mapped[str] = mapped_column(String(60), default="Asia/Almaty")
    opening_hours: Mapped[str] = mapped_column(Text, default="")
    brand_start: Mapped[str] = mapped_column(String(7), default="#173d37")
    brand_end: Mapped[str] = mapped_column(String(7), default="#547f55")
    brand_accent: Mapped[str] = mapped_column(String(7), default="#b97842")
