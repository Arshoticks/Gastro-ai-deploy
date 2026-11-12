from fastapi import FastAPI, Depends, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from datetime import date, datetime, time, timedelta, timezone
import asyncio
import json
import logging
import os
import re
from typing import Any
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
from .models import Account, Customer, MenuItem, Order
from .recommendations import allergens_blocked, recommendation_engine
from .schemas import ChatRequest, GuestRegistration, LoginRequest, OrderCreate, PreferencesUpdate, RatingUpdate

app = FastAPI(title="Gasto AI API", version="1.0.0")
logger = logging.getLogger(__name__)
origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
        },
        "orders": {
            "item_id": "INTEGER REFERENCES menu_items(id)",
            "rating": "INTEGER",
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
    return {
        "id": account.id,
        "email": account.email,
        "role": account.role,
        "customer_id": account.customer_id,
        "name": account.customer.name if account.customer else account.email,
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

@app.get("/customers")
def get_customers(db: Session = Depends(get_db), account: Account = Depends(require_staff)):
    customers = db.query(Customer).order_by(Customer.id).all()
    return [serialize_customer(customer) for customer in customers]

@app.get("/customers/{customer_id}")
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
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

@app.put("/orders/{order_id}/rating")
def rate_order(
    order_id: int,
    data: RatingUpdate,
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_account),
):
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

def _fallback_chat(
    message: str,
    customer: Customer,
    menu: list[MenuItem],
    ranked: list[dict[str, Any]],
    extra_allergens: list[str] | None = None,
) -> str:
    mentioned = next((item for item in menu if _item_mentioned(message, item)), None)
    asks_details = any(
        word in message.lower()
        for word in (
            "ingredient", "contain", "price", "cost", "safe", "allergy", "allergic",
            "сколько", "состав", "стоит", "аллерген", "безопас", "аллерги", "можно ли",
        )
    )
    if mentioned and asks_details:
        answer = f"{mentioned.name} costs {mentioned.price:,.0f} ₸. Ingredients on file: {', '.join(csv_list(mentioned.ingredients)) or 'not provided'}."
        if mentioned.allergens:
            answer += f" Declared allergens: {', '.join(csv_list(mentioned.allergens))}."
        if (customer.allergies or extra_allergens) and not mentioned.allergen_info_complete:
            answer += " Allergy information for this dish is incomplete, so I cannot confirm it is safe."
        elif (customer.allergies or extra_allergens) and allergens_blocked(customer, mentioned, extra_allergens):
            answer += " This dish conflicts with your saved allergy profile and is excluded from recommendations."
        else:
            answer += " Please confirm ingredients and cross-contact with restaurant staff."
        return answer

    if ranked:
        suggestions = "; ".join(
            f"{result['item'].name} ({result['item'].price:,.0f} ₸) — {', '.join(result['reasons'][:2])}"
            for result in ranked[:3]
        )
        answer = f"Based on your saved preferences, you could try: {suggestions}."
    else:
        answer = "I couldn't find a dish matching your saved preferences. Ask the restaurant team to help."
    if customer.allergies or extra_allergens:
        answer += " I excluded dishes with matching or incomplete allergen information; staff must still verify cross-contact."
    return answer

def _ask_ollama(message: str, customer: Customer, menu: list[MenuItem], history: list[dict[str, str]]) -> list[int] | None:
    base_url = os.getenv("OLLAMA_URL", "http://ollama:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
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
        "Never claim a dish is safe for an allergy; the restaurant must confirm ingredients and cross-contact. "
        f"Guest preferences: {json.dumps(guest_context)}. "
        f"Recent conversation: {json.dumps(history)}. "
        f"Candidate menu: {json.dumps(context)}. Guest request: {message}"
    )
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")

    def send_request():
        request = Request(
            f"{base_url}/api/generate", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlopen(request, timeout=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "2"))) as response:
            result = json.loads(response.read().decode("utf-8"))
            answer = result.get("response")
            if not isinstance(answer, str):
                return None
            selection = json.loads(answer)
            ids = selection.get("recommended_item_ids")
            allowed_ids = {item.id for item in menu}
            if not isinstance(ids, list) or any(type(item_id) is not int or item_id not in allowed_ids for item_id in ids):
                return None
            return ids[:3]

    try:
        return send_request()
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        logger.info("Ollama is unavailable or returned an invalid selection; using the local rule-based assistant")
        return None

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
    else:
        customer_id = data.customer_id
    if customer_id is None:
        raise HTTPException(status_code=422, detail="A customer must be selected")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(404, "Customer not found")
    menu = db.query(MenuItem).filter(MenuItem.available == 1).all()
    history = db.query(Order).filter(Order.customer_id == customer.id).all()
    extra_allergens = _allergen_terms_from_message(data.message)
    ranked = recommendation_engine.rank(customer, menu, history, query=data.message, extra_allergens=extra_allergens)
    chat_menu = [result["item"] for result in ranked]
    mentioned = any(_item_mentioned(data.message, item) for item in menu)
    asks_details = any(
        word in data.message.lower()
        for word in (
            "ingredient", "contain", "price", "cost", "safe", "allergy", "allergic",
            "сколько", "состав", "стоит", "аллерген", "безопас", "аллерги", "можно ли",
        )
    )
    selected_ids = None
    if not mentioned and not asks_details:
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
            selected = ranked[:3]
        suggestions = "; ".join(
            f"{result['item'].name} ({result['item'].price:,.0f} ₸) — {', '.join(result['reasons'][:2])}"
            for result in selected
        )
        answer = (
            f"Here are a few thoughtful matches: {suggestions}."
            if suggestions
            else "I couldn't find a dish matching your saved preferences. Ask the restaurant team to help."
        )
        if customer.allergies or extra_allergens:
            answer += " I excluded dishes with matching or incomplete allergen information; staff must still verify cross-contact."
        mode = "ollama"
    return {
        "answer": answer,
        "mode": mode,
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

@app.get("/reports/daily")
def daily_report(
    report_date: date = Query(default_factory=date.today, alias="date"),
    db: Session = Depends(get_db),
    account: Account = Depends(require_staff),
):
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
