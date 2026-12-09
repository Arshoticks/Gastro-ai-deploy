from fastapi import FastAPI, Depends, HTTPException, Query, Request as FastAPIRequest, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from datetime import date, datetime, time, timedelta, timezone
import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from uuid import uuid4
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .database import Base, engine, get_db, SessionLocal
from .auth import (
    DUMMY_PASSWORD_HASH,
    clear_session_cookie,
    get_current_account,
    hash_password,
    require_customer_access,
    require_staff,
    set_session_cookie,
    verify_password,
)
from .models import Account, Customer, Expense, InventoryItem, MenuItem, MenuRecipeIngredient, Order, RestaurantSettings, StaffProfile, StockMovement
from .recommendations import allergens_blocked, assess_compatibility, recommendation_engine
from .schemas import ChatRequest, ExpenseWrite, GuestRegistration, InventoryItemCreate, InventoryItemUpdate, LoginRequest, MenuItemWrite, MenuRecipeWrite, OrderCreate, OrderStatusUpdate, PreferencesUpdate, RatingUpdate, RestaurantSettingsWrite, StaffCreate, StaffUpdate, StockMovementWrite
from .ollama_restaurant import ask_restaurant_assistant, ollama_base_url, ollama_status
from .general_assistant import answer_general_question

app = FastAPI(title="Gastro ai API", version="1.0.0")
logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parents[1] / "uploads"))).resolve()
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {
    "image/jpeg": (".jpg", lambda content: content.startswith(b"\xff\xd8\xff")),
    "image/png": (".png", lambda content: content.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": (".webp", lambda content: content.startswith(b"RIFF") and content[8:12] == b"WEBP"),
}
STAFF_PERMISSIONS = {
    "manager": {"inventory", "menu", "orders", "finance", "staff", "settings", "customers"},
    "chef": {"inventory", "menu"},
    "server": {"orders", "customers"},
    "cashier": {"orders", "finance"},
}
origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR), check_dir=False), name="uploads")

def require_staff_permission(account: Account, permission: str) -> None:
    require_staff(account)
    profile = account.staff_profile
    staff_role = profile.staff_role if profile else "manager"
    if permission not in STAFF_PERMISSIONS[staff_role]:
        raise HTTPException(status_code=403, detail=f"Your staff role does not have {permission} permission")

def csv_list(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]

def serialize_customer(customer: Customer):
    return {
        "id": customer.id, "name": customer.name, "email": customer.email,
        "status": customer.status, "allergies": csv_list(customer.allergies),
        "diet": customer.diet, "notes": customer.notes,
        "cuisine_preferences": csv_list(customer.cuisine_preferences),
        "favorite_dishes": csv_list(customer.favorite_dishes),
        "disliked_ingredients": csv_list(customer.disliked_ingredients),
        "budget_min": customer.budget_min, "budget_max": customer.budget_max,
        "spice_level": customer.spice_level,
    }

def serialize_menu(item: MenuItem):
    return {
        "id": item.id, "name": item.name, "category": item.category,
        "description": item.description, "ingredients": csv_list(item.ingredients),
        "allergens": csv_list(item.allergens), "diet_tags": csv_list(item.diet_tags),
        "price": item.price, "available": bool(item.available),
        "cuisine": item.cuisine, "spice_level": item.spice_level,
        "allergen_info_complete": bool(item.allergen_info_complete),
        "image_url": item.image_url,
        "calories": item.calories,
    }

def serialize_inventory_item(item: InventoryItem):
    return {
        "id": item.id, "name": item.name, "unit": item.unit,
        "quantity": item.quantity, "low_stock_threshold": item.low_stock_threshold,
        "low_stock": item.quantity <= item.low_stock_threshold, "is_active": item.is_active,
        "unit_cost": item.unit_cost,
    }

def serialize_menu_recipe(db: Session, menu_item: MenuItem):
    rows = db.query(MenuRecipeIngredient, InventoryItem).join(
        InventoryItem, InventoryItem.id == MenuRecipeIngredient.inventory_item_id
    ).filter(
        MenuRecipeIngredient.menu_item_id == menu_item.id
    ).order_by(MenuRecipeIngredient.id).all()
    ingredients = []
    complete_cost = bool(rows)
    total_cost = 0.0
    for recipe_line, inventory_item in rows:
        line_cost = None
        if inventory_item.is_active and inventory_item.unit_cost is not None:
            line_cost = round(recipe_line.quantity_per_serving * inventory_item.unit_cost, 2)
            total_cost += line_cost
        else:
            complete_cost = False
        ingredients.append({
            "inventory_item_id": inventory_item.id,
            "name": inventory_item.name,
            "unit": inventory_item.unit,
            "quantity_per_serving": recipe_line.quantity_per_serving,
            "unit_cost": inventory_item.unit_cost,
            "estimated_line_cost": line_cost,
            "is_active": inventory_item.is_active,
        })
    estimated_food_cost = round(total_cost, 2) if complete_cost else None
    return {
        "menu_item_id": menu_item.id,
        "menu_item_name": menu_item.name,
        "menu_price": menu_item.price,
        "ingredients": ingredients,
        "estimated_food_cost_per_serving": estimated_food_cost,
        "estimated_gross_profit_per_serving": (
            round(menu_item.price - estimated_food_cost, 2)
            if estimated_food_cost is not None else None
        ),
        "estimated_gross_margin_percent": (
            round((menu_item.price - estimated_food_cost) / menu_item.price * 100, 2)
            if estimated_food_cost is not None and menu_item.price > 0 else None
        ),
        "cost_basis": "Current ingredient unit costs; this is not historical cost accounting.",
        "recipe_complete": bool(rows),
        "cost_complete": complete_cost,
    }

def serialize_movement(movement: StockMovement):
    return {
        "id": movement.id, "item_id": movement.item_id, "delta": movement.delta,
        "reason": movement.reason, "created_at": movement.created_at.isoformat(),
        "created_by_account_id": movement.created_by_account_id,
    }

def serialize_expense(expense: Expense):
    return {
        "id": expense.id, "category": expense.category, "amount": expense.amount,
        "incurred_on": expense.incurred_on.isoformat(), "notes": expense.notes,
        "is_void": expense.is_void,
    }

def serialize_staff(profile: StaffProfile):
    return {
        "account_id": profile.account_id,
        "email": profile.account.email,
        "full_name": profile.full_name,
        "job_title": profile.job_title,
        "staff_role": profile.staff_role,
        "permissions": sorted(STAFF_PERMISSIONS[profile.staff_role]),
        "is_active": profile.account.is_active,
    }

def migrate_schema():
    additions = {
        "customers": {
            "cuisine_preferences": "TEXT NOT NULL DEFAULT ''",
            "favorite_dishes": "TEXT NOT NULL DEFAULT ''",
            "disliked_ingredients": "TEXT NOT NULL DEFAULT ''",
            "budget_min": "FLOAT",
            "budget_max": "FLOAT",
            "spice_level": "INTEGER NOT NULL DEFAULT 1",
        },
        "menu_items": {
            "cuisine": "VARCHAR(80) NOT NULL DEFAULT 'Unknown'",
            "spice_level": "INTEGER NOT NULL DEFAULT 0",
            "allergen_info_complete": "BOOLEAN NOT NULL DEFAULT FALSE",
            "image_url": "VARCHAR(255)",
            "calories": "INTEGER",
        },
        "orders": {
            "item_id": "INTEGER REFERENCES menu_items(id)",
            "rating": "INTEGER",
        },
        "inventory_items": {
            "unit_cost": "FLOAT",
        },
        "restaurant_settings": {
            "brand_start": "VARCHAR(7) NOT NULL DEFAULT '#173d37'",
            "brand_end": "VARCHAR(7) NOT NULL DEFAULT '#547f55'",
            "brand_accent": "VARCHAR(7) NOT NULL DEFAULT '#b97842'",
        },
    }
    with engine.begin() as connection:
        inspector = inspect(connection)
        for table, columns in additions.items():
            existing = {column["name"] for column in inspector.get_columns(table)}
            for column, sql_type in columns.items():
                if column not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))

def seed_data(seed_demo_data: bool = True):
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    if not seed_demo_data:
        return
    db = SessionLocal()
    try:
        if not db.query(Customer).first():
            db.add_all([
                Customer(id=1, name="Alex Morgan", email="alex@example.com", status="Regular",
                         allergies="peanuts", diet="No restriction", notes="Prefers sauces on the side"),
                Customer(id=2, name="Dana Lee", email="dana@example.com", status="VIP",
                         allergies="", diet="Vegetarian", notes="No onions, if possible"),
            ])
            db.add_all([
                MenuItem(name="Roasted chicken bowl", category="Mains",
                         description="Roasted chicken, rice and seasonal greens.",
                         ingredients="chicken,rice,spinach,olive oil,lemon,garlic",
                         allergens="", diet_tags="gluten-free,high-protein", price=3200,
                         cuisine="Mediterranean", spice_level=0, allergen_info_complete=True),
                MenuItem(name="Creamy mushroom pasta", category="Mains",
                         description="Pasta with mushrooms and a silky cream sauce.",
                         ingredients="wheat pasta,mushrooms,cream,parmesan,garlic,butter",
                         allergens="wheat,milk", diet_tags="vegetarian", price=2900,
                         cuisine="Italian", spice_level=0, allergen_info_complete=True),
                MenuItem(name="Peanut sesame noodles", category="Mains",
                         description="Cold noodles with a peanut-sesame dressing.",
                         ingredients="wheat noodles,peanuts,sesame,soy sauce,lime,chili",
                         allergens="wheat,peanuts,soy,sesame", diet_tags="vegetarian", price=2600,
                         cuisine="Asian", spice_level=3, allergen_info_complete=True),
                MenuItem(name="Lentil garden salad", category="Salads",
                         description="Lentils, cucumber, tomato and lemon dressing.",
                         ingredients="lentils,cucumber,tomato,parsley,lemon,olive oil",
                         allergens="", diet_tags="vegan,vegetarian,gluten-free", price=2100,
                         cuisine="Mediterranean", spice_level=0, allergen_info_complete=True),
                MenuItem(name="Salmon with potatoes", category="Mains",
                         description="Pan-seared salmon with baby potatoes and dill.",
                         ingredients="salmon,potatoes,dill,lemon,olive oil",
                         allergens="fish", diet_tags="gluten-free,high-protein", price=4200,
                         cuisine="European", spice_level=0, allergen_info_complete=True),
                MenuItem(name="Berry oat crumble", category="Desserts",
                         description="Warm berries with an oat crumble topping.",
                         ingredients="berries,oats,butter,brown sugar,wheat flour",
                         allergens="milk,wheat", diet_tags="vegetarian", price=1500,
                         cuisine="European", spice_level=0, allergen_info_complete=True),
            ])
            db.commit()
        if db.query(Order).count() == 0:
            customer = db.query(Customer).filter(Customer.id == 1).first()
            items = db.query(MenuItem).limit(3).all()
            for idx, item in enumerate(items):
                db.add(Order(customer_id=customer.id, item_name=item.name,
                             quantity=idx + 1, total=item.price * (idx + 1),
                             status="Completed"))
            db.commit()
    finally:
        db.close()

@app.on_event("startup")
def startup():
    seed_demo_data = os.getenv("SEED_DEMO_DATA", "false").strip().lower() in {"1", "true", "yes"}
    seed_data(seed_demo_data=seed_demo_data)

@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.error("Database health check failed (%s)", type(error).__name__)
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ok", "database": "ok"}

def serialize_session(account: Account):
    staff_profile = account.staff_profile if account.role == "staff" else None
    return {
        "id": account.id,
        "email": account.email,
        "role": account.role,
        "customer_id": account.customer_id,
        "name": account.customer.name if account.customer else staff_profile.full_name if staff_profile else account.email,
        "staff_role": staff_profile.staff_role if staff_profile else "manager" if account.role == "staff" else None,
        "permissions": sorted(STAFF_PERMISSIONS[staff_profile.staff_role]) if staff_profile else sorted(STAFF_PERMISSIONS["manager"]) if account.role == "staff" else [],
    }

@app.post("/auth/register", status_code=201)
def register_guest(data: GuestRegistration, response: Response, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    existing_account = db.query(Account).filter(func.lower(Account.email) == email).first()
    existing_customer = db.query(Customer).filter(func.lower(Customer.email) == email).first()
    if existing_account or existing_customer:
        raise HTTPException(
            status_code=409,
            detail="This email is already in use. Contact restaurant staff if you need to link an existing guest profile.",
        )

    customer = Customer(name=data.name.strip(), email=email)
    db.add(customer)
    try:
        db.flush()
        account = Account(email=email, password_hash=hash_password(data.password), role="guest", customer_id=customer.id)
        db.add(account)
        db.commit()
        db.refresh(account)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email is already in use.") from None
    set_session_cookie(response, account)
    return serialize_session(account)

@app.post("/auth/login")
def login(data: LoginRequest, response: Response, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    account = db.query(Account).filter(func.lower(Account.email) == email).first()
    password_hash = account.password_hash if account else DUMMY_PASSWORD_HASH
    password_matches = verify_password(data.password, password_hash)
    if not account or not account.is_active or not password_matches:
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    set_session_cookie(response, account)
    return serialize_session(account)

@app.get("/auth/me")
def current_session(account: Account = Depends(get_current_account)):
    return serialize_session(account)

@app.post("/auth/logout", status_code=204)
def logout(response: Response, account: Account = Depends(get_current_account)):
    clear_session_cookie(response)
    response.status_code = 204
    return response

@app.get("/menu")
def get_menu(db: Session = Depends(get_db)):
    return [serialize_menu(item) for item in db.query(MenuItem).filter(MenuItem.available == 1).all()]

@app.get("/menu/manage")
def get_managed_menu(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    require_staff_permission(account, "menu")
    return [serialize_menu(item) for item in db.query(MenuItem).order_by(MenuItem.id).all()]

@app.post("/menu", status_code=201)
def create_menu_item(
    data: MenuItemWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "menu")
    item = MenuItem(
        name=data.name.strip(),
        category=data.category.strip(),
        description=data.description.strip(),
        ingredients=",".join(data.ingredients),
        allergens=",".join(data.allergens),
        diet_tags=",".join(data.diet_tags),
        price=data.price,
        available=int(data.available),
        cuisine=data.cuisine.strip(),
        spice_level=data.spice_level,
        allergen_info_complete=data.allergen_info_complete,
        calories=data.calories,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return serialize_menu(item)

@app.put("/menu/{item_id}")
def update_menu_item(
    item_id: int,
    data: MenuItemWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "menu")
    item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    item.name = data.name.strip()
    item.category = data.category.strip()
    item.description = data.description.strip()
    item.ingredients = ",".join(data.ingredients)
    item.allergens = ",".join(data.allergens)
    item.diet_tags = ",".join(data.diet_tags)
    item.price = data.price
    item.available = int(data.available)
    item.cuisine = data.cuisine.strip()
    item.spice_level = data.spice_level
    item.allergen_info_complete = data.allergen_info_complete
    item.calories = data.calories
    db.commit()
    db.refresh(item)
    return serialize_menu(item)

@app.delete("/menu/{item_id}", status_code=204)
def archive_menu_item(
    item_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "menu")
    item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    item.available = 0
    db.commit()
    return Response(status_code=204)

def require_recipe_permissions(account: Account) -> None:
    require_staff_permission(account, "menu")
    require_staff_permission(account, "inventory")

@app.get("/menu/{item_id}/recipe")
def get_menu_recipe(
    item_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_recipe_permissions(account)
    menu_item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not menu_item:
        raise HTTPException(404, "Menu item not found")
    return serialize_menu_recipe(db, menu_item)

@app.put("/menu/{item_id}/recipe")
def update_menu_recipe(
    item_id: int,
    data: MenuRecipeWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_recipe_permissions(account)
    menu_item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not menu_item:
        raise HTTPException(404, "Menu item not found")
    item_ids = [line.inventory_item_id for line in data.ingredients]
    inventory_items = db.query(InventoryItem).filter(
        InventoryItem.id.in_(item_ids),
        InventoryItem.is_active.is_(True),
    ).all() if item_ids else []
    if len(inventory_items) != len(item_ids):
        raise HTTPException(422, "Each recipe ingredient must reference an active inventory item")
    db.query(MenuRecipeIngredient).filter(
        MenuRecipeIngredient.menu_item_id == menu_item.id
    ).delete(synchronize_session=False)
    db.add_all([
        MenuRecipeIngredient(
            menu_item_id=menu_item.id,
            inventory_item_id=line.inventory_item_id,
            quantity_per_serving=line.quantity_per_serving,
        )
        for line in data.ingredients
    ])
    db.commit()
    return serialize_menu_recipe(db, menu_item)

def remove_uploaded_image(image_url: str | None) -> None:
    if not image_url or not image_url.startswith("/uploads/"):
        return
    image_path = UPLOAD_DIR / Path(image_url).name
    if image_path.parent == UPLOAD_DIR and image_path.is_file():
        image_path.unlink()

@app.post("/menu/{item_id}/image")
async def upload_menu_image(
    item_id: int,
    request: FastAPIRequest,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "menu")
    item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    image_type = IMAGE_TYPES.get(content_type)
    if image_type is None:
        raise HTTPException(415, "Upload a JPEG, PNG, or WebP image")
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Images must be 5 MB or smaller")
    content = bytes(content)
    if not image_type[1](content):
        raise HTTPException(415, "The uploaded file does not match its image type")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}{image_type[0]}"
    image_path = UPLOAD_DIR / filename
    image_path.write_bytes(content)
    previous_url = item.image_url
    item.image_url = f"/uploads/{filename}"
    try:
        db.commit()
        db.refresh(item)
    except SQLAlchemyError as error:
        db.rollback()
        image_path.unlink(missing_ok=True)
        logger.error("Could not save uploaded menu image (%s)", type(error).__name__)
        raise HTTPException(500, "Could not save the menu image") from None
    remove_uploaded_image(previous_url)
    return serialize_menu(item)

@app.delete("/menu/{item_id}/image")
def delete_menu_image(
    item_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "menu")
    item = db.query(MenuItem).filter(MenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    previous_url = item.image_url
    item.image_url = None
    db.commit()
    remove_uploaded_image(previous_url)
    return Response(status_code=204)

@app.get("/inventory")
def get_inventory(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    require_staff_permission(account, "inventory")
    items = db.query(InventoryItem).filter(InventoryItem.is_active.is_(True)).order_by(InventoryItem.name).all()
    return [serialize_inventory_item(item) for item in items]

@app.post("/inventory", status_code=201)
def create_inventory_item(
    data: InventoryItemCreate,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "inventory")
    item = InventoryItem(
        name=data.name, unit=data.unit, quantity=data.starting_quantity,
        low_stock_threshold=data.low_stock_threshold,
        unit_cost=data.unit_cost,
    )
    db.add(item)
    db.flush()
    if data.starting_quantity:
        db.add(StockMovement(
            item_id=item.id, delta=data.starting_quantity,
            reason="Opening balance", created_by_account_id=account.id,
        ))
    db.commit()
    db.refresh(item)
    return serialize_inventory_item(item)

@app.put("/inventory/{item_id}")
def update_inventory_item(
    item_id: int,
    data: InventoryItemUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "inventory")
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Inventory item not found")
    if data.unit != item.unit and db.query(StockMovement.id).filter(StockMovement.item_id == item_id).first():
        raise HTTPException(409, "Unit cannot be changed after stock movements have been recorded")
    item.name = data.name
    item.unit = data.unit
    item.low_stock_threshold = data.low_stock_threshold
    item.is_active = data.is_active
    if "unit_cost" in data.model_fields_set:
        item.unit_cost = data.unit_cost
    db.commit()
    db.refresh(item)
    return serialize_inventory_item(item)

@app.delete("/inventory/{item_id}", status_code=204)
def archive_inventory_item(
    item_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "inventory")
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Inventory item not found")
    item.is_active = False
    db.commit()
    return Response(status_code=204)

@app.post("/inventory/{item_id}/movements", status_code=201)
def create_stock_movement(
    item_id: int,
    data: StockMovementWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "inventory")
    item = db.query(InventoryItem).filter(
        InventoryItem.id == item_id, InventoryItem.is_active.is_(True)
    ).with_for_update().first()
    if not item:
        raise HTTPException(404, "Active inventory item not found")
    if item.quantity + data.delta < 0:
        raise HTTPException(422, "Stock cannot be reduced below zero")
    item.quantity += data.delta
    movement = StockMovement(
        item_id=item.id, delta=data.delta, reason=data.reason,
        created_by_account_id=account.id,
    )
    db.add(movement)
    db.commit()
    db.refresh(movement)
    return serialize_movement(movement)

@app.get("/inventory/movements")
def get_stock_movements(
    item_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "inventory")
    query = db.query(StockMovement).order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
    if item_id is not None:
        query = query.filter(StockMovement.item_id == item_id)
    return [serialize_movement(movement) for movement in query.limit(limit).all()]

@app.get("/staff")
def get_staff(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    require_staff_permission(account, "staff")
    accounts = db.query(Account).filter(Account.role == "staff").order_by(Account.id).all()
    staff = []
    for member in accounts:
        if member.staff_profile:
            staff.append(serialize_staff(member.staff_profile))
        else:
            staff.append({
                "account_id": member.id, "email": member.email, "full_name": member.email,
                "job_title": "Legacy staff", "staff_role": "manager",
                "permissions": sorted(STAFF_PERMISSIONS["manager"]), "is_active": member.is_active,
            })
    return staff

@app.post("/staff", status_code=201)
def create_staff_member(
    data: StaffCreate,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "staff")
    existing = db.query(Account).filter(func.lower(Account.email) == data.email).first()
    existing_customer = db.query(Customer).filter(func.lower(Customer.email) == data.email).first()
    if existing or existing_customer:
        raise HTTPException(409, "This email address is already in use")
    member = Account(email=data.email, password_hash=hash_password(data.password), role="staff")
    db.add(member)
    try:
        db.flush()
        profile = StaffProfile(
            account_id=member.id, full_name=data.full_name,
            job_title=data.job_title.strip(), staff_role=data.staff_role,
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This email address is already in use") from None
    return serialize_staff(profile)

@app.put("/staff/{account_id}")
def update_staff_member(
    account_id: int,
    data: StaffUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "staff")
    member = db.query(Account).filter(Account.id == account_id, Account.role == "staff").first()
    if not member:
        raise HTTPException(404, "Staff account not found")
    if account_id == account.id and (not data.is_active or data.staff_role != "manager"):
        raise HTTPException(409, "You cannot deactivate or demote your own staff account")
    profile = member.staff_profile
    if profile is None:
        profile = StaffProfile(account_id=member.id, full_name=data.full_name)
        db.add(profile)
    profile.full_name = data.full_name
    profile.job_title = data.job_title.strip()
    profile.staff_role = data.staff_role
    member.is_active = data.is_active
    db.commit()
    db.refresh(profile)
    return serialize_staff(profile)

def serialize_brand(settings: RestaurantSettings | None) -> dict[str, str]:
    return {
        "name": settings.name if settings and settings.name else "Gastro AI",
        "brand_start": settings.brand_start if settings else "#173d37",
        "brand_end": settings.brand_end if settings else "#547f55",
        "brand_accent": settings.brand_accent if settings else "#b97842",
    }


@app.get("/restaurant/brand")
def get_public_brand(db: Session = Depends(get_db)):
    return serialize_brand(db.query(RestaurantSettings).filter(RestaurantSettings.id == 1).first())


@app.get("/settings")
def get_restaurant_settings(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    require_staff_permission(account, "settings")
    settings = db.query(RestaurantSettings).filter(RestaurantSettings.id == 1).first()
    if not settings:
        return {
            "configured": False, "name": "", "address": "", "phone": "", "email": "",
            "currency": "KZT", "timezone": "Asia/Almaty", "opening_hours": "",
            **serialize_brand(None),
        }
    return {"configured": True, **{
        key: getattr(settings, key)
        for key in ("name", "address", "phone", "email", "currency", "timezone", "opening_hours", "brand_start", "brand_end", "brand_accent")
    }}

@app.put("/settings")
def update_restaurant_settings(
    data: RestaurantSettingsWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "settings")
    settings = db.query(RestaurantSettings).filter(RestaurantSettings.id == 1).first()
    if settings is None:
        settings = RestaurantSettings(id=1)
        db.add(settings)
    for key, value in data.model_dump().items():
        setattr(settings, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    db.refresh(settings)
    return {"configured": True, **{
        key: getattr(settings, key)
        for key in ("name", "address", "phone", "email", "currency", "timezone", "opening_hours", "brand_start", "brand_end", "brand_accent")
    }}

@app.get("/menu/recommendations")
def recommendations(
    customer_id: int | None = Query(default=None, ge=1),
    allergens: str = "",
    diet: str = "",
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "guest":
        if account.customer_id is None:
            raise HTTPException(status_code=403, detail="Guest profile is not available")
        customer_id = account.customer_id
    elif customer_id is None:
        customer_id = 1
    require_customer_access(account, customer_id)
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(404, "Customer not found")
    if allergens:
        customer.allergies = allergens
    if diet:
        customer.diet = diet
    menu = db.query(MenuItem).filter(MenuItem.available == 1).all()
    history = db.query(Order).filter(Order.customer_id == customer_id).all()
    ranked = recommendation_engine.rank(customer, menu, history)
    return {
        "items": [
            {
                **serialize_menu(result["item"]),
                "match_score": result["score"],
                "match_reasons": result["reasons"],
                "allergen_status": "declared" if result["allergen_info_complete"] else "unknown",
            }
            for result in ranked
        ],
        "excluded_count": max(0, len(menu) - len(ranked)),
        "engine": "semantic+rules" if any(result["semantic_used"] for result in ranked) else "rules",
        "safety_note": "Allergy matches are hard exclusions. Menu data cannot verify cross-contact; confirm ingredients with restaurant staff.",
    }


@app.get("/menu/compatibility")
def menu_compatibility(
    customer_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "guest":
        customer_id = account.customer_id
    elif customer_id is None:
        raise HTTPException(422, "Select a customer")
    if customer_id is None:
        raise HTTPException(403, "Guest profile is not available")
    require_customer_access(account, customer_id)
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if customer is None:
        raise HTTPException(404, "Customer not found")
    return {str(item.id): assess_compatibility(customer, item)
            for item in db.query(MenuItem).filter(MenuItem.available == 1).all()}


@app.get("/menu/{item_id}")
def get_menu_item(item_id: int, db: Session = Depends(get_db)):
    item = db.query(MenuItem).filter(MenuItem.id == item_id, MenuItem.available == 1).first()
    if item is None:
        raise HTTPException(404, "Menu item not found")
    return serialize_menu(item)

@app.get("/customers")
def get_customers(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    require_staff_permission(account, "customers")
    customers = db.query(Customer).order_by(Customer.id).all()
    return [serialize_customer(customer) for customer in customers]

@app.get("/customers/{customer_id}")
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "staff":
        require_staff_permission(account, "customers")
    require_customer_access(account, customer_id)
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(404, "Customer not found")
    return serialize_customer(c)

@app.put("/customers/{customer_id}/preferences")
def update_preferences(
    customer_id: int,
    data: PreferencesUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "staff":
        require_staff_permission(account, "customers")
    require_customer_access(account, customer_id)
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(404, "Customer not found")
    if account.role != "staff" and "status" in data.model_fields_set:
        raise HTTPException(status_code=403, detail="Only staff can change customer status")
    if data.name is not None:
        c.name = data.name
    c.allergies = ",".join(data.allergies)
    c.diet = data.diet
    if data.status is not None:
        c.status = data.status
    c.notes = data.notes
    c.cuisine_preferences = ",".join(data.cuisine_preferences)
    c.favorite_dishes = ",".join(data.favorite_dishes)
    c.disliked_ingredients = ",".join(data.disliked_ingredients)
    c.budget_min = data.budget_min
    c.budget_max = data.budget_max
    c.spice_level = data.spice_level
    if c.budget_min is not None and c.budget_max is not None and c.budget_min > c.budget_max:
        raise HTTPException(422, "Minimum budget cannot exceed maximum budget")
    db.commit()
    db.refresh(c)
    return serialize_customer(c)

@app.get("/orders")
def get_orders(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "staff":
        require_staff_permission(account, "orders")
    query = db.query(Order).order_by(Order.created_at.desc())
    if account.role == "guest":
        if account.customer_id is None:
            return []
        query = query.filter(Order.customer_id == account.customer_id)
    orders = query.limit(limit).all()
    return [{"id": o.id, "customer_id": o.customer_id, "customer_name": o.customer.name,
             "item_id": o.item_id, "rating": o.rating,
             "item_name": o.item_name, "quantity": o.quantity, "total": o.total,
             "status": o.status, "created_at": o.created_at.isoformat()} for o in orders]

@app.post("/orders")
def create_order(
    data: OrderCreate,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "staff":
        require_staff_permission(account, "orders")
    if account.role == "guest":
        customer_id = account.customer_id
        if customer_id is None:
            raise HTTPException(status_code=403, detail="Guest profile is not available")
    else:
        customer_id = data.customer_id
    if customer_id is None:
        raise HTTPException(status_code=422, detail="A customer must be selected")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    item = db.query(MenuItem).filter(MenuItem.id == data.item_id, MenuItem.available == 1).first()
    if not customer or not item:
        raise HTTPException(404, "Customer or menu item not found")
    if allergens_blocked(customer, item):
        raise HTTPException(400, "Order blocked: allergen details conflict with or are missing for your saved allergy. Ask staff to verify.")
    order = Order(customer_id=customer.id, item_id=item.id, item_name=item.name, quantity=data.quantity,
                  total=round(item.price * data.quantity, 2), status="Placed")
    db.add(order)
    db.commit()
    db.refresh(order)
    return {"id": order.id, "message": "Order recorded", "total": order.total}

@app.put("/orders/{order_id}/status")
def update_order_status(
    order_id: int,
    data: OrderStatusUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "orders")
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404, "Order not found")
    order.status = data.status
    db.commit()
    db.refresh(order)
    return {"id": order.id, "status": order.status}

@app.put("/orders/{order_id}/rating")
def rate_order(
    order_id: int,
    data: RatingUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "staff":
        require_staff_permission(account, "orders")
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(404, "Order not found")
    require_customer_access(account, order.customer_id)
    order.rating = data.rating
    db.commit()
    return {"id": order.id, "rating": order.rating}

def _allergen_terms_from_message(message: str) -> list[str]:
    normalized = message.lower()
    aliases = {
        "peanuts": ("peanut", "groundnut", "арахис", "арахиса"),
        "tree nuts": ("tree nut", "almond", "cashew", "walnut", "hazelnut", "pistachio", "орех", "орехи", "орехов"),
        "milk": ("milk", "dairy", "lactose", "молоко", "молока", "молоке"),
        "eggs": ("egg", "яйцо", "яйца", "яиц"),
        "wheat": ("wheat", "gluten", "пшеница", "пшеницы", "глютен"),
        "soy": ("soy", "soya", "соя"),
        "sesame": ("sesame", "кунжут", "кунжута"),
        "fish": ("fish", "рыба", "рыбы", "рыбе", "рыбу"),
        "shellfish": ("shellfish", "shrimp", "prawn", "crab", "морепродукты", "креветки"),
    }
    return [
        allergen for allergen, words in aliases.items()
        if any(re.search(rf"\b{re.escape(word)}{ 's?' if word.isascii() else ''}\b", normalized) for word in words)
    ]

def _item_mentioned(message: str, item: MenuItem) -> bool:
    normalized = message.lower()
    return item.name.lower() in normalized or any(
        len(word) > 3 and re.search(rf"\b{re.escape(word)}\b", normalized)
        for word in item.name.lower().split()
    )

_DINING_COPY = {
    "en": {
        "details": "{name} costs {price:,.0f} ₸. Ingredients on file: {ingredients}.",
        "not_listed": "not provided",
        "allergens": " Declared allergens: {allergens}.",
        "incomplete": " Allergy information for this dish is incomplete, so I cannot confirm it is safe.",
        "excluded": " This dish contains an allergen from your profile or question and is excluded from recommendations.",
        "confirm": " Please confirm ingredients and cross-contact with restaurant staff.",
        "suggestion": "From the available menu, I recommend: {suggestions}.",
        "ask_dish": "Tell me the dish name, and I will show its listed ingredients and allergens.",
        "no_match": "I couldn't find an available dish matching your request. Please ask the restaurant team for help.",
        "allergy_note": " Dishes with matching or incomplete allergen information were excluded; staff should still verify cross-contact.",
    },
    "ru": {
        "details": "{name} стоит {price:,.0f} ₸. В составе по меню указано: {ingredients}.",
        "not_listed": "не указано",
        "allergens": " Указанные аллергены: {allergens}.",
        "incomplete": " Информация об аллергенах неполная, поэтому я не могу подтвердить безопасность блюда.",
        "excluded": " В составе есть аллерген из вашего профиля или вопроса, поэтому блюдо исключено из рекомендаций.",
        "confirm": " Пожалуйста, уточните состав и возможный контакт с аллергенами у сотрудников ресторана.",
        "suggestion": "Из доступного меню могу предложить: {suggestions}.",
        "ask_dish": "Напишите название блюда, и я покажу указанные в меню ингредиенты и аллергены.",
        "no_match": "В доступном меню не нашлось блюда, подходящего под ваш запрос. Уточните варианты у команды ресторана.",
        "allergy_note": " Блюда с совпадающими аллергенами или неполной информацией исключены; возможный контакт с аллергенами нужно уточнить у сотрудников.",
    },
}


def _chat_language(message: str) -> str:
    return "ru" if re.search(r"[\u0400-\u04ff]", message) else "en"


def _recommendation_answer(message: str, ranked: list[dict[str, Any]]) -> str:
    copy = _DINING_COPY[_chat_language(message)]
    if not ranked:
        return copy["no_match"]
    suggestions = "; ".join(
        f"{result['item'].name} ({result['item'].price:,.0f} ₸)"
        for result in ranked[:3]
    )
    return copy["suggestion"].format(suggestions=suggestions)


def _fallback_chat(
    message: str,
    customer: Customer,
    menu: list[MenuItem],
    ranked: list[dict[str, Any]],
    extra_allergens: list[str] | None = None,
) -> str:
    copy = _DINING_COPY[_chat_language(message)]
    mentioned = next((item for item in menu if _item_mentioned(message, item)), None)
    asks_details = any(
        word in message.lower()
        for word in (
            "ingredient", "contain", "price", "cost", "safe", "allergy", "allergic",
            "сколько", "состав", "стоит", "цена", "стоимость", "ингредиент", "аллерген",
            "безопас", "аллерги", "можно ли", "содержит",
        )
    )
    if mentioned and asks_details:
        answer = copy["details"].format(
            name=mentioned.name,
            price=mentioned.price,
            ingredients=", ".join(csv_list(mentioned.ingredients)) or copy["not_listed"],
        )
        if mentioned.allergens:
            answer += copy["allergens"].format(allergens=", ".join(csv_list(mentioned.allergens)))
        if (customer.allergies or extra_allergens) and not mentioned.allergen_info_complete:
            answer += copy["incomplete"]
        elif (customer.allergies or extra_allergens) and allergens_blocked(customer, mentioned, extra_allergens):
            answer += copy["excluded"]
        else:
            answer += copy["confirm"]
        return answer

    if asks_details and not mentioned and re.search(r"ingredient|состав|ингредиент|содержит", message.lower()):
        return copy["ask_dish"]

    answer = _recommendation_answer(message, ranked)
    if customer.allergies or extra_allergens:
        answer += copy["allergy_note"]
    return answer


def _is_dining_question(message: str, menu: list[MenuItem]) -> bool:
    if any(_item_mentioned(message, item) for item in menu):
        return True
    if re.match(r"^(что такое|что значит|объясни|what is|explain)\b", message.casefold()):
        return False
    return bool(re.search(
        r"menu|dish|food|eat|ingredient|allerg|diet|spic|budget|price|recipe|"
        r"mediterranean|italian|japanese|korean|something|would like|recommend|"
        r"меню|блюд|ед[ауе]|поесть|ужин|состав|ингредиент|аллерг|диет|остр|бюджет|цен|рецепт|рекоменд|посовет|"
        r"мәзір|тағам|аллерг|құрам",
        message.casefold(),
    ))


def _general_fallback(message: str) -> str:
    if _chat_language(message) == "ru":
        return (
            "Я могу отвечать на вопросы о профиле, составе и подборе блюд. "
            "Модель для ответов на произвольные темы сейчас не подключена. "
            "Пока она не подключена, не буду придумывать ответ."
        )
    return (
        "I can help with your profile, dish ingredients, and menu recommendations. "
        "The model for open-ended general questions is not connected yet. "
        "I won't invent an answer while it is unavailable."
    )

def _ask_ollama(message: str, customer: Customer, menu: list[MenuItem], history: list[dict[str, str]]) -> list[int] | None:
    base_url = ollama_base_url()
    model = os.getenv("OLLAMA_MODEL", "qwen3:1.7b").strip()
    context = [
        {
            "name": item.name, "price": item.price, "ingredients": csv_list(item.ingredients),
            "allergens": csv_list(item.allergens),
            "allergen_info_complete": bool(item.allergen_info_complete),
            "available": bool(item.available),
        }
        for item in menu
    ]
    guest_context = {
        "allergies": csv_list(customer.allergies),
        "diet": customer.diet,
        "cuisine_preferences": csv_list(customer.cuisine_preferences),
        "favorite_dishes": csv_list(customer.favorite_dishes),
        "disliked_ingredients": csv_list(customer.disliked_ingredients),
        "budget_min": customer.budget_min,
        "budget_max": customer.budget_max,
        "spice_level": customer.spice_level,
    }
    prompt = (
        "Select up to three menu item IDs from the supplied menu that best answer the guest's dining request. "
        "Return only a JSON object with this exact shape: {\"recommended_item_ids\": [1, 2]}. "
        "Use only IDs in the supplied menu. Do not include commentary. "
        "When the guest requests ingredients, select only dishes whose recorded ingredients support every requested ingredient. "
        "Do not infer ingredients that are not listed. If nothing fits, return an empty list. "
        "Never claim a dish is safe for an allergy; the restaurant must confirm ingredients and cross-contact. "
        f"Guest preferences: {json.dumps(guest_context)}. "
        f"Recent conversation: {json.dumps(history)}. "
        f"Candidate menu: {json.dumps(context)}. Guest request: {message}"
    )
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0},
    }).encode("utf-8")

    def send_request():
        request = Request(
            f"{base_url}/api/generate", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlopen(request, timeout=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "20"))) as response:
            result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result, dict):
                return None
            answer = result.get("response")
            if not isinstance(answer, str):
                return None
            selection = json.loads(answer)
            if not isinstance(selection, dict):
                return None
            ids = selection.get("recommended_item_ids")
            allowed_ids = {item.id for item in menu}
            if (
                not isinstance(ids, list)
                or not ids
                or any(type(item_id) is not int or item_id not in allowed_ids for item_id in ids)
            ):
                return None
            return ids[:3]

    try:
        return send_request()
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        logger.info("Ollama is unavailable or returned an invalid selection; using the local rule-based assistant")
        return None

@app.get("/ai/status", dependencies=[Depends(require_staff)])
def get_ai_status():
    return ollama_status(force_refresh=True)

@app.post("/chat")
async def chat(
    data: ChatRequest,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
    if account.role == "guest":
        customer_id = account.customer_id
        if customer_id is None:
            raise HTTPException(status_code=403, detail="Guest profile is not available")
    elif data.assistant_mode == "restaurant":
        profile = account.staff_profile
        staff_role = profile.staff_role if profile else "manager"
        permissions = set(STAFF_PERMISSIONS.get(staff_role, set()))
        if not permissions.intersection({"orders", "menu", "inventory", "finance"}):
            raise HTTPException(
                status_code=403,
                detail="Your staff role does not have access to restaurant analytics",
            )
        try:
            return await ask_restaurant_assistant(
                data.message,
                [{"role": turn.role, "content": turn.content} for turn in data.history],
                db,
                permissions,
            )
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(
                status_code=503,
                detail=f"Restaurant analytics configuration is invalid: {error}",
            ) from error
    else:
        require_staff_permission(account, "customers")
        customer_id = data.customer_id
    if customer_id is None:
        raise HTTPException(status_code=422, detail="A customer must be selected")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(404, "Customer not found")
    menu = db.query(MenuItem).filter(MenuItem.available == 1).all()
    if not _is_dining_question(data.message, menu):
        history_turns = [{"role": turn.role, "content": turn.content} for turn in data.history]
        general_answer = await asyncio.to_thread(answer_general_question, data.message, history_turns)
        return {
            "answer": general_answer or _general_fallback(data.message),
            "mode": "openai" if general_answer else "rules",
            "assistant_mode": "dining",
            "data_sources": ["General AI"] if general_answer else ["Gastro AI help"],
            "recommendations": [],
        }
    history = db.query(Order).filter(Order.customer_id == customer.id).all()
    extra_allergens = _allergen_terms_from_message(data.message)
    ranked = recommendation_engine.rank(customer, menu, history, query=data.message, extra_allergens=extra_allergens)
    chat_menu = [result["item"] for result in ranked]
    mentioned = any(_item_mentioned(data.message, item) for item in menu)
    asks_details = any(
        word in data.message.lower()
        for word in (
            "ingredient", "contain", "price", "cost", "safe", "allergy", "allergic",
            "сколько", "состав", "стоит", "цена", "стоимость", "ингредиент", "аллерген",
            "безопас", "аллерги", "можно ли", "содержит",
        )
    )
    selected_ids = None
    if not mentioned and not asks_details and chat_menu:
        history = [
            {"role": turn.role, "content": turn.content}
            for turn in data.history[-8:]
        ]
        selected_ids = await asyncio.to_thread(_ask_ollama, data.message, customer, chat_menu, history)
    if mentioned or asks_details or selected_ids is None:
        answer = _fallback_chat(data.message, customer, menu, ranked, extra_allergens)
        mode = "rules"
    else:
        selected = [result for result in ranked if result["item"].id in selected_ids]
        if not selected:
            answer = _fallback_chat(data.message, customer, menu, ranked, extra_allergens)
            mode = "rules"
        else:
            answer = _recommendation_answer(data.message, selected)
            if customer.allergies or extra_allergens:
                answer += _DINING_COPY[_chat_language(data.message)]["allergy_note"]
            mode = "ollama"
    return {
        "answer": answer,
        "mode": mode,
        "assistant_mode": "dining",
        "data_sources": ["Available menu", "Saved guest preferences"],
        "recommendations": [
            {
                **serialize_menu(result["item"]),
                "match_score": result["score"],
                "match_reasons": result["reasons"],
                "allergen_status": "declared" if result["allergen_info_complete"] else "unknown",
            }
            for result in ranked[:3]
        ],
    }

@app.get("/expenses")
def get_expenses(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "Start date must not be after end date")
    query = db.query(Expense).filter(Expense.is_void.is_(False)).order_by(
        Expense.incurred_on.desc(), Expense.id.desc()
    )
    if start_date:
        query = query.filter(Expense.incurred_on >= start_date)
    if end_date:
        query = query.filter(Expense.incurred_on <= end_date)
    return [serialize_expense(expense) for expense in query.limit(500).all()]

@app.post("/expenses", status_code=201)
def create_expense(
    data: ExpenseWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    expense = Expense(**data.model_dump())
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return serialize_expense(expense)

@app.put("/expenses/{expense_id}")
def update_expense(
    expense_id: int,
    data: ExpenseWrite,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    expense = db.query(Expense).filter(
        Expense.id == expense_id, Expense.is_void.is_(False)
    ).first()
    if not expense:
        raise HTTPException(404, "Expense not found")
    for key, value in data.model_dump().items():
        setattr(expense, key, value)
    db.commit()
    db.refresh(expense)
    return serialize_expense(expense)

@app.delete("/expenses/{expense_id}", status_code=204)
def void_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    expense = db.query(Expense).filter(
        Expense.id == expense_id, Expense.is_void.is_(False)
    ).first()
    if not expense:
        raise HTTPException(404, "Expense not found")
    expense.is_void = True
    db.commit()
    return Response(status_code=204)

@app.get("/finance/summary")
def finance_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    end = end_date or date.today()
    start = start_date or end.replace(day=1)
    if start > end:
        raise HTTPException(422, "Start date must not be after end date")
    if (end - start).days > 366:
        raise HTTPException(422, "Date range cannot exceed 367 days")
    start_time = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_time = datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc)
    completed_orders = db.query(Order).filter(
        Order.status == "Completed",
        Order.created_at >= start_time,
        Order.created_at < end_time,
    ).all()
    expenses = db.query(Expense).filter(
        Expense.is_void.is_(False),
        Expense.incurred_on >= start,
        Expense.incurred_on <= end,
    ).order_by(Expense.incurred_on.desc(), Expense.id.desc()).all()
    revenue = round(sum(order.total for order in completed_orders), 2)
    expense_total = round(sum(expense.amount for expense in expenses), 2)
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "completed_orders": len(completed_orders),
        "revenue": revenue,
        "expenses": expense_total,
        "profit_before_tax": round(revenue - expense_total, 2),
        "average_completed_order": round(revenue / len(completed_orders), 2) if completed_orders else 0,
        "expense_items": [serialize_expense(expense) for expense in expenses],
    }

@app.get("/reports/daily")
def daily_report(
    report_date: date = Query(default_factory=date.today, alias="date"),
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
    require_staff_permission(account, "finance")
    start = datetime.combine(report_date, time.min).replace(tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    orders = db.query(Order).filter(Order.created_at >= start, Order.created_at < end).all()
    completed_orders = [order for order in orders if order.status == "Completed"]
    revenue = sum(order.total for order in completed_orders)
    item_totals = {}
    for order in completed_orders:
        item_totals[order.item_name] = item_totals.get(order.item_name, 0) + order.quantity
    completed_count = len(completed_orders)
    return {
        "date": report_date.isoformat(),
        "orders_count": len(orders),
        "items_sold": sum(order.quantity for order in completed_orders),
        "revenue": round(revenue, 2),
        "average_order": round(revenue / completed_count, 2) if completed_count else 0,
        "top_items": [{"name": k, "quantity": v} for k, v in sorted(item_totals.items(), key=lambda x: x[1], reverse=True)],
        "orders": [{"id": o.id, "customer": o.customer.name, "item": o.item_name,
                    "quantity": o.quantity, "total": o.total, "status": o.status,
                    "time": o.created_at.isoformat(), "rating": o.rating} for o in orders],
    }
