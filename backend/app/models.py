from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone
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
