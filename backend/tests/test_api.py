import asyncio
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("AUTH_SECRET_KEY", "unit-test-session-signing-key-with-at-least-32-bytes")

from app import database, main
from app.ai_tools import execute_tool, tool_definitions
from app import ollama_restaurant, restaurant_analytics
from app.schemas import ChatRequest, ExpenseWrite, GuestRegistration, InventoryItemCreate, InventoryItemUpdate, LoginRequest, MenuItemWrite, MenuRecipeWrite, OrderCreate, OrderStatusUpdate, PreferencesUpdate, RatingUpdate, RecipeIngredientWrite, RestaurantSettingsWrite, StaffCreate, StaffUpdate, StockMovementWrite


LEGACY_SCHEMA = (
    "CREATE TABLE customers (id INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, "
    "email VARCHAR(180) NOT NULL, status VARCHAR(40) NOT NULL, allergies TEXT NOT NULL, "
    "diet VARCHAR(40) NOT NULL, notes TEXT NOT NULL)",
    "CREATE TABLE menu_items (id INTEGER PRIMARY KEY, name VARCHAR(140) NOT NULL, "
    "category VARCHAR(60) NOT NULL, description TEXT NOT NULL, ingredients TEXT NOT NULL, "
    "allergens TEXT NOT NULL, diet_tags VARCHAR(180) NOT NULL, price FLOAT NOT NULL, "
    "available INTEGER NOT NULL)",
    "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, "
    "item_name VARCHAR(140) NOT NULL, quantity INTEGER NOT NULL, total FLOAT NOT NULL, "
    "status VARCHAR(40) NOT NULL, created_at DATETIME NOT NULL)",
    "CREATE TABLE inventory_items (id INTEGER PRIMARY KEY, name VARCHAR(140) NOT NULL, "
    "unit VARCHAR(30) NOT NULL, quantity FLOAT NOT NULL, "
    "low_stock_threshold FLOAT NOT NULL, is_active BOOLEAN NOT NULL)",
)


class ApiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        with self.engine.begin() as connection:
            for statement in LEGACY_SCHEMA:
                connection.execute(text(statement))
            connection.execute(text(
                "INSERT INTO inventory_items "
                "(id, name, unit, quantity, low_stock_threshold, is_active) "
                "VALUES (77, 'Legacy flour', 'kg', 12, 3, 1)"
            ))

        self.session_factory = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.original_engine = main.engine
        self.original_factory = main.SessionLocal
        self.original_database_engine = database.engine
        self.original_database_factory = database.SessionLocal
        main.engine = self.engine
        main.SessionLocal = self.session_factory
        database.engine = self.engine
        database.SessionLocal = self.session_factory
        main.seed_data()
        self.db = self.session_factory()
        self.staff = main.Account(
            email="staff@example.test",
            password_hash=main.hash_password("staff-password-for-tests"),
            role="staff",
        )
        self.db.add(self.staff)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        main.engine = self.original_engine
        main.SessionLocal = self.original_factory
        database.engine = self.original_database_engine
        database.SessionLocal = self.original_database_factory
        self.engine.dispose()

    def test_guest_registration_and_login_create_http_only_session(self):
        registration_response = main.Response()
        registered = main.register_guest(
            GuestRegistration(
                name="New Guest",
                email="New.Guest@example.test",
                password="a-long-test-password",
            ),
            registration_response,
            self.db,
        )
        self.assertEqual(registered["role"], "guest")
        self.assertEqual(registered["email"], "new.guest@example.test")
        self.assertIn("httponly", registration_response.headers["set-cookie"].lower())

        login_response = main.Response()
        logged_in = main.login(
            LoginRequest(email="NEW.GUEST@example.test", password="a-long-test-password"),
            login_response,
            self.db,
        )
        self.assertEqual(logged_in["id"], registered["id"])
        self.assertIn("gasto_session=", login_response.headers["set-cookie"])

    def test_guest_accounts_cannot_claim_legacy_customer_emails(self):
        with self.assertRaises(HTTPException) as error:
            main.register_guest(
                GuestRegistration(
                    name="Existing Guest",
                    email="alex@example.com",
                    password="a-long-test-password",
                ),
                main.Response(),
                self.db,
            )
        self.assertEqual(error.exception.status_code, 409)

    def test_guest_access_is_limited_to_its_own_profile_and_orders(self):
        result = main.register_guest(
            GuestRegistration(
                name="Private Guest",
                email="private@example.test",
                password="a-long-test-password",
            ),
            main.Response(),
            self.db,
        )
        guest = self.db.query(main.Account).filter(main.Account.id == result["id"]).one()

        with self.assertRaises(HTTPException) as profile_error:
            main.get_customer(1, self.db, guest)
        self.assertEqual(profile_error.exception.status_code, 403)

        item = self.db.query(main.MenuItem).filter(main.MenuItem.allergen_info_complete.is_(True)).first()
        placed = main.create_order(OrderCreate(customer_id=1, item_id=item.id), self.db, guest)
        stored_order = self.db.query(main.Order).filter(main.Order.id == placed["id"]).one()
        self.assertEqual(stored_order.customer_id, guest.customer_id)
        guest_orders = main.get_orders(limit=100, db=self.db, account=guest)
        self.assertEqual([order["id"] for order in guest_orders], [placed["id"]])

        with self.assertRaises(HTTPException) as directory_error:
            main.require_staff(guest)
        self.assertEqual(directory_error.exception.status_code, 403)

    def test_guest_cannot_change_staff_managed_customer_status(self):
        result = main.register_guest(
            GuestRegistration(
                name="Status Guest",
                email="status@example.test",
                password="a-long-test-password",
            ),
            main.Response(),
            self.db,
        )
        guest = self.db.query(main.Account).filter(main.Account.id == result["id"]).one()

        with self.assertRaises(HTTPException) as error:
            main.update_preferences(
                guest.customer_id,
                PreferencesUpdate(status="VIP"),
                self.db,
                guest,
            )
        self.assertEqual(error.exception.status_code, 403)

    def test_existing_database_is_migrated_and_allergy_filtered(self):
        columns = {
            table: {column["name"] for column in inspect(self.engine).get_columns(table)}
            for table in ("customers", "menu_items", "orders")
        }
        self.assertIn("cuisine_preferences", columns["customers"])
        self.assertIn("allergen_info_complete", columns["menu_items"])
        self.assertIn("image_url", columns["menu_items"])
        self.assertIn("rating", columns["orders"])
        self.assertIn("unit_cost", {column["name"] for column in inspect(self.engine).get_columns("inventory_items")})
        self.assertTrue(inspect(self.engine).has_table("menu_recipe_ingredients"))
        legacy_inventory = self.db.query(main.InventoryItem).filter_by(id=77).one()
        self.assertEqual(legacy_inventory.quantity, 12)
        self.assertIsNone(legacy_inventory.unit_cost)
        for table in ("inventory_items", "stock_movements", "expenses", "staff_profiles", "restaurant_settings"):
            self.assertTrue(inspect(self.engine).has_table(table), table)

        result = main.recommendations(customer_id=1, allergens="", diet="", db=self.db, account=self.staff)
        item_names = [item["name"] for item in result["items"]]

        self.assertIn("Lentil garden salad", item_names)
        self.assertNotIn("Peanut sesame noodles", item_names)
        self.assertTrue(all(item["allergen_status"] == "declared" for item in result["items"]))

    def test_preferences_orders_and_ratings_are_persisted(self):
        update = PreferencesUpdate(
            name="Alex Morgan",
            allergies=["peanuts"],
            diet="Vegetarian",
            cuisine_preferences=["Italian"],
            favorite_dishes=["Creamy mushroom pasta"],
            disliked_ingredients=["cilantro"],
            budget_max=3500,
            spice_level=0,
        )
        saved = main.update_preferences(1, update, self.db, self.staff)
        self.assertEqual(saved["cuisine_preferences"], ["Italian"])
        self.assertEqual(saved["budget_max"], 3500)

        pasta = next(item for item in main.get_menu(self.db) if item["name"] == "Creamy mushroom pasta")
        order = main.create_order(OrderCreate(customer_id=1, item_id=pasta["id"]), self.db, self.staff)
        rating = main.rate_order(order["id"], RatingUpdate(rating=5), self.db, self.staff)

        self.assertEqual(rating["rating"], 5)
        self.assertEqual(main.get_orders(limit=100, db=self.db, account=self.staff)[0]["rating"], 5)
        self.assertEqual(main.get_orders(limit=100, db=self.db, account=self.staff)[0]["status"], "Placed")

    def test_staff_can_track_order_status_and_guests_cannot_change_it(self):
        item = self.db.query(main.MenuItem).filter(main.MenuItem.allergen_info_complete.is_(True)).first()
        created = main.create_order(OrderCreate(customer_id=1, item_id=item.id), self.db, self.staff)

        updated = main.update_order_status(
            created["id"], OrderStatusUpdate(status="Preparing"), self.db, self.staff
        )
        self.assertEqual(updated["status"], "Preparing")

        guest_result = main.register_guest(
            GuestRegistration(
                name="Order Guest",
                email="order-guest@example.test",
                password="a-long-test-password",
            ),
            main.Response(),
            self.db,
        )
        guest = self.db.query(main.Account).filter(main.Account.id == guest_result["id"]).one()
        with self.assertRaises(HTTPException) as error:
            main.update_order_status(
                created["id"], OrderStatusUpdate(status="Completed"), self.db, guest
            )
        self.assertEqual(error.exception.status_code, 403)

        completed = main.update_order_status(
            created["id"], OrderStatusUpdate(status="Completed"), self.db, self.staff
        )
        self.assertEqual(completed["status"], "Completed")
        daily = main.daily_report(date.today(), self.db, self.staff)
        self.assertGreaterEqual(daily["revenue"], item.price)

    def test_staff_can_manage_menu_without_deleting_order_history(self):
        with self.assertRaises(ValidationError):
            MenuItemWrite(name="   ", category="Mains", price=1000)

        created = main.create_menu_item(
            MenuItemWrite(
                name="Seasonal soup",
                category="Starters",
                ingredients=["carrot", "lentils"],
                allergens=[],
                diet_tags=["vegan"],
                price=1800,
            ),
            self.db,
            self.staff,
        )
        self.assertIn(created["id"], [item["id"] for item in main.get_menu(self.db)])

        updated = main.update_menu_item(
            created["id"],
            MenuItemWrite(
                name="Seasonal soup",
                category="Starters",
                ingredients=["carrot", "lentils"],
                allergens=[],
                diet_tags=["vegan"],
                price=2000,
                available=False,
            ),
            self.db,
            self.staff,
        )
        self.assertEqual(updated["price"], 2000)
        main.archive_menu_item(created["id"], self.db, self.staff)
        self.assertNotIn(created["id"], [item["id"] for item in main.get_menu(self.db)])
        self.assertIn(created["id"], [item["id"] for item in main.get_managed_menu(self.db, self.staff)])

        guest_result = main.register_guest(
            GuestRegistration(
                name="Menu Guest",
                email="menu-guest@example.test",
                password="a-long-test-password",
            ),
            main.Response(),
            self.db,
        )
        guest = self.db.query(main.Account).filter(main.Account.id == guest_result["id"]).one()
        with self.assertRaises(HTTPException) as error:
            main.create_menu_item(
                MenuItemWrite(name="Unauthorized", category="Mains", price=1000),
                self.db,
                guest,
            )
        self.assertEqual(error.exception.status_code, 403)

    def test_order_is_blocked_when_allergen_metadata_is_unknown(self):
        item = self.db.query(main.MenuItem).filter(main.MenuItem.name == "Lentil garden salad").one()
        item.allergen_info_complete = False
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            main.create_order(OrderCreate(customer_id=1, item_id=item.id), self.db, self.staff)

        self.assertEqual(error.exception.status_code, 400)

    def test_chat_uses_rules_when_ollama_is_unavailable(self):
        previous_url = os.environ.get("OLLAMA_URL")
        previous_timeout = os.environ.get("OLLAMA_TIMEOUT_SECONDS")
        previous_no_proxy = os.environ.get("NO_PROXY")
        os.environ["OLLAMA_URL"] = "http://127.0.0.1:1"
        os.environ["OLLAMA_TIMEOUT_SECONDS"] = "0.2"
        os.environ["NO_PROXY"] = "localhost,127.0.0.1"
        try:
            result = asyncio.run(
                main.chat(
                    ChatRequest(customer_id=1, message="I would like something Mediterranean"),
                    self.db,
                    self.staff,
                )
            )
        finally:
            if previous_url is None:
                os.environ.pop("OLLAMA_URL", None)
            else:
                os.environ["OLLAMA_URL"] = previous_url
            if previous_timeout is None:
                os.environ.pop("OLLAMA_TIMEOUT_SECONDS", None)
            else:
                os.environ["OLLAMA_TIMEOUT_SECONDS"] = previous_timeout
            if previous_no_proxy is None:
                os.environ.pop("NO_PROXY", None)
            else:
                os.environ["NO_PROXY"] = previous_no_proxy

        self.assertEqual(result["mode"], "rules")
        self.assertTrue(result["recommendations"])
        self.assertTrue(
            any(item["name"] in result["answer"] for item in result["recommendations"])
        )

    def test_general_question_uses_optional_model_without_sending_profile(self):
        with patch("app.main.answer_general_question", return_value="Gravity attracts masses.") as provider:
            result = asyncio.run(main.chat(
                ChatRequest(customer_id=1, message="What is gravity?"), self.db, self.staff,
            ))
        self.assertEqual(result["mode"], "openai")
        self.assertEqual(result["answer"], "Gravity attracts masses.")
        provider.assert_called_once_with("What is gravity?", [])

    def test_general_question_explains_when_model_is_unavailable(self):
        with patch("app.main.answer_general_question", return_value=None):
            result = asyncio.run(main.chat(
                ChatRequest(customer_id=1, message="Что такое гравитация?"), self.db, self.staff,
            ))
        self.assertEqual(result["mode"], "rules")
        self.assertIn("не подключена", result["answer"])

    def test_staff_restaurant_chat_uses_permission_filtered_fallback(self):
        self.staff.staff_profile = main.StaffProfile(
            full_name="Kitchen Lead",
            staff_role="chef",
        )
        self.db.commit()
        unavailable = {
            "reachable": False,
            "model": "configured model",
            "model_available": False,
            "tool_calling_supported": False,
            "available": False,
            "error": "Ollama is unavailable.",
        }
        with patch("app.ollama_restaurant.ollama_status", return_value=unavailable):
            result = asyncio.run(
                main.chat(
                    ChatRequest(assistant_mode="restaurant", message="How is the restaurant doing?"),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["assistant_mode"], "restaurant")
        self.assertEqual(result["mode"], "rules")
        self.assertIn("Inventory and stock movements", result["data_sources"])
        self.assertIn("Menu catalog", result["data_sources"])
        self.assertNotIn("Orders and sales", result["data_sources"])
        self.assertNotIn("Finance and expenses", result["data_sources"])
        self.assertNotIn("revenue", result["answer"].lower())

    def test_orders_only_staff_fallback_does_not_read_unavailable_modules(self):
        self.staff.staff_profile = main.StaffProfile(
            full_name="Dining Server",
            staff_role="server",
        )
        self.db.commit()
        unavailable = {
            "reachable": False,
            "model": "configured model",
            "model_available": False,
            "tool_calling_supported": False,
            "available": False,
            "error": "Ollama is unavailable.",
        }
        with patch("app.ollama_restaurant.ollama_status", return_value=unavailable):
            result = asyncio.run(
                main.chat(
                    ChatRequest(assistant_mode="restaurant", message="How are sales?"),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "rules")
        self.assertEqual(result["data_sources"], ["Orders and sales"])
        self.assertNotIn("inventory", result["answer"].lower())

    def test_restaurant_assistant_executes_only_role_allowed_tools(self):
        first_response = {
            "message": {
                "role": "assistant",
                "tool_calls": [{
                    "function": {
                        "name": "get_inventory_status",
                        "arguments": {"period": "today"},
                    },
                }],
            },
        }
        final_response = {
            "message": {
                "role": "assistant",
                "content": "There are no items below their configured threshold today.",
            },
        }
        available = {
            "reachable": True,
            "model": "test-model",
            "model_available": True,
            "tool_calling_supported": True,
            "available": True,
            "error": None,
        }
        with (
            patch("app.ollama_restaurant.ollama_status", return_value=available),
            patch(
                "app.ollama_restaurant._request_json",
                side_effect=[first_response, final_response],
            ) as request,
        ):
            result = asyncio.run(
                main.chat(
                    ChatRequest(assistant_mode="restaurant", message="Anything low in stock today?"),
                    self.db,
                    self.staff,
                )
            )

        offered = {tool["function"]["name"] for tool in request.call_args_list[0].args[1]["tools"]}
        self.assertIn("get_inventory_status", offered)
        self.assertIn("get_finance_analytics", offered)
        self.assertEqual(result["mode"], "ollama")
        self.assertEqual(result["data_sources"], ["Inventory and stock movements"])
        self.assertEqual(result["answer"], final_response["message"]["content"])

    def test_restaurant_assistant_reports_model_timeout_and_uses_verified_data(self):
        available = {
            "reachable": True,
            "model": "test-model",
            "model_available": True,
            "tool_calling_supported": True,
            "available": True,
            "error": None,
        }
        with (
            patch("app.ollama_restaurant.ollama_status", return_value=available),
            patch("app.ollama_restaurant._request_json", side_effect=TimeoutError),
        ):
            result = asyncio.run(
                main.chat(
                    ChatRequest(assistant_mode="restaurant", message="How are sales today?"),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "rules")
        self.assertIn("timed out", result["ollama_status"]["error"])
        self.assertIn("Orders and sales", result["data_sources"])

    def test_chef_cannot_query_finance_or_use_guest_dining_context(self):
        self.staff.staff_profile = main.StaffProfile(full_name="Kitchen Lead", staff_role="chef")
        self.db.commit()
        with self.assertRaises(PermissionError):
            execute_tool("get_finance_analytics", {}, self.db, {"inventory", "menu"})

        with self.assertRaises(HTTPException) as error:
            asyncio.run(
                main.chat(
                    ChatRequest(assistant_mode="dining", customer_id=1, message="Tell me about this guest"),
                    self.db,
                    self.staff,
                )
            )
        self.assertEqual(error.exception.status_code, 403)

    def test_order_analytics_counts_completed_revenue_only(self):
        item = self.db.query(main.MenuItem).first()
        customer = self.db.query(main.Customer).first()
        start, end, timezone_name, period = restaurant_analytics.resolve_period(self.db, "today")
        before = restaurant_analytics.order_analytics(
            self.db, start, end, timezone_name, period
        )
        now = datetime.now(timezone.utc)
        self.db.add_all([
            main.Order(
                customer_id=customer.id,
                item_id=item.id,
                item_name=item.name,
                quantity=2,
                total=1800,
                status="Completed",
                created_at=now,
            ),
            main.Order(
                customer_id=customer.id,
                item_id=item.id,
                item_name=item.name,
                quantity=1,
                total=900,
                status="Preparing",
                created_at=now,
            ),
        ])
        self.db.commit()

        result = restaurant_analytics.order_analytics(
            self.db, start, end, timezone_name, period
        )

        self.assertEqual(result["total_orders"], before["total_orders"] + 2)
        self.assertEqual(result["completed_orders"], before["completed_orders"] + 1)
        self.assertEqual(result["recorded_revenue"], before["recorded_revenue"] + 1800)
        self.assertEqual(
            result["orders_by_status"].get("Preparing"),
            before["orders_by_status"].get("Preparing", 0) + 1,
        )
        dish = next(entry for entry in result["top_dishes"] if entry["name"] == item.name)
        previous_units = next(
            (entry["units_sold"] for entry in before["top_dishes"] if entry["name"] == item.name),
            0,
        )
        self.assertEqual(dish["units_sold"], previous_units + 2)

    def test_ollama_status_requires_model_tool_capability(self):
        with (
            patch.dict(os.environ, {"OLLAMA_MODEL": "qwen3:8b"}),
            patch(
                "app.ollama_restaurant._request_json",
                side_effect=[
                    {"models": [{"name": "qwen3:8b"}]},
                    {"capabilities": ["completion", "tools"]},
                ],
            ),
        ):
            status = ollama_restaurant.ollama_status(force_refresh=True)
        self.assertTrue(status["reachable"])
        self.assertTrue(status["model_available"])
        self.assertTrue(status["tool_calling_supported"])
        self.assertTrue(status["available"])

        with (
            patch.dict(os.environ, {"OLLAMA_MODEL": "qwen3:8b"}),
            patch(
                "app.ollama_restaurant._request_json",
                side_effect=[
                    {"models": [{"name": "qwen3:8b"}]},
                    {"capabilities": ["completion"]},
                ],
            ),
        ):
            status = ollama_restaurant.ollama_status(force_refresh=True)
        self.assertFalse(status["tool_calling_supported"])
        self.assertFalse(status["available"])

    def test_ollama_url_and_default_model_are_configurable(self):
        with patch.dict(
            os.environ,
            {
                "OLLAMA_BASE_URL": "http://127.0.0.1:11435/",
                "OLLAMA_URL": "http://legacy-host:11434",
                "OLLAMA_MODEL": "custom:latest",
            },
            clear=True,
        ):
            self.assertEqual(ollama_restaurant.ollama_base_url(), "http://127.0.0.1:11435")
            self.assertEqual(ollama_restaurant._model_name(), "custom:latest")

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ollama_restaurant.ollama_base_url(), "http://localhost:11434")
            self.assertEqual(ollama_restaurant._model_name(), "qwen3:1.7b")

    def test_tool_arguments_are_bounded_and_additional_keys_are_rejected(self):
        self.assertEqual(len(tool_definitions({"inventory"})), 2)
        with self.assertRaises(ValidationError):
            execute_tool(
                "get_inventory_status",
                {"period": "this_month", "sql": "SELECT * FROM accounts"},
                self.db,
                {"inventory"},
            )
        with self.assertRaises(ValidationError):
            execute_tool(
                "get_inventory_status",
                {"start_date": "2026-01-01"},
                self.db,
                {"inventory"},
            )

    def test_chat_applies_an_allergy_mentioned_in_the_message(self):
        result = asyncio.run(
            main.chat(
                ChatRequest(customer_id=2, message="I have a peanut allergy. Recommend a dish"),
                self.db,
                self.staff,
            )
        )

        self.assertEqual(result["mode"], "rules")
        self.assertFalse(
            any(item["name"] == "Peanut sesame noodles" for item in result["recommendations"])
        )

    def test_chat_asks_for_dish_name_when_ingredient_question_is_unspecified(self):
        result = asyncio.run(main.chat(
            ChatRequest(customer_id=2, message="Какие ингредиенты входят в блюдо?"),
            self.db,
            self.staff,
        ))
        self.assertIn("название блюда", result["answer"].lower())

    def test_chat_excludes_dairy_for_russian_milk_question(self):
        result = asyncio.run(main.chat(
            ChatRequest(customer_id=2, message="Что мне можно без молока?"),
            self.db,
            self.staff,
        ))
        self.assertFalse(any(item["name"] == "Creamy mushroom pasta" for item in result["recommendations"]))

    def test_chat_uses_validated_local_ollama_selection(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            {"response": '{"recommended_item_ids": [4]}'}
        ).encode("utf-8")

        with patch("app.main.urlopen", return_value=response):
            result = asyncio.run(
                main.chat(
                    ChatRequest(customer_id=1, message="I would like a Mediterranean dish"),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "ollama")
        self.assertIn("Lentil garden salad", result["answer"])
        self.assertFalse(any(item["name"] == "Peanut sesame noodles" for item in result["recommendations"]))

    def test_chat_russian_ingredient_request_is_menu_grounded_without_ollama(self):
        message = "Посоветуй мне ужин с курицей, рисом и овощами."
        with patch("app.main._ask_ollama", return_value=None):
            result = asyncio.run(
                main.chat(
                    ChatRequest(customer_id=1, message=message),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "rules")
        self.assertTrue(result["answer"].startswith("Из доступного меню могу предложить:"))
        self.assertEqual(
            [item["name"] for item in result["recommendations"]],
            ["Roasted chicken bowl"],
        )
        self.assertIn("Roasted chicken bowl", result["answer"])

    def test_chat_does_not_recommend_unavailable_or_ingredient_mismatched_dishes(self):
        chicken_bowl = self.db.query(main.MenuItem).filter(
            main.MenuItem.name == "Roasted chicken bowl"
        ).one()
        chicken_bowl.available = 0
        self.db.commit()

        with patch("app.main._ask_ollama", return_value=None):
            result = asyncio.run(
                main.chat(
                    ChatRequest(
                        customer_id=1,
                        message="Посоветуй мне ужин с курицей, рисом и овощами.",
                    ),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "rules")
        self.assertEqual(result["recommendations"], [])
        self.assertIn("не нашлось блюда", result["answer"])
        self.assertNotIn("Roasted chicken bowl", result["answer"])

    def test_chat_uses_grounded_fallback_when_model_selects_no_items(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            {"response": '{"recommended_item_ids": []}'}
        ).encode("utf-8")

        with patch("app.main.urlopen", return_value=response):
            result = asyncio.run(
                main.chat(
                    ChatRequest(
                        customer_id=1,
                        message="Посоветуй мне ужин с курицей, рисом и овощами.",
                    ),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(result["mode"], "rules")
        self.assertEqual(
            [item["name"] for item in result["recommendations"]],
            ["Roasted chicken bowl"],
        )
        self.assertIn("Roasted chicken bowl", result["answer"])

    def test_chat_sends_original_russian_request_to_configured_ollama_model(self):
        item = self.db.query(main.MenuItem).filter(
            main.MenuItem.name == "Roasted chicken bowl"
        ).one()
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            {"response": json.dumps({"recommended_item_ids": [item.id]})}
        ).encode("utf-8")
        captured = {}

        def fake_urlopen(request, timeout):
            captured["url"] = request.full_url
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return response

        message = "Посоветуй мне ужин с курицей, рисом и овощами."
        with (
            patch.dict(
                os.environ,
                {
                    "OLLAMA_BASE_URL": "http://localhost:11434",
                    "OLLAMA_MODEL": "qwen3:1.7b",
                    "OLLAMA_TIMEOUT_SECONDS": "20",
                },
            ),
            patch("app.main.urlopen", side_effect=fake_urlopen),
        ):
            result = asyncio.run(
                main.chat(
                    ChatRequest(customer_id=1, message=message),
                    self.db,
                    self.staff,
                )
            )

        self.assertEqual(captured["url"], "http://localhost:11434/api/generate")
        self.assertEqual(captured["payload"]["model"], "qwen3:1.7b")
        self.assertIn(message, captured["payload"]["prompt"])
        self.assertEqual(captured["payload"]["think"], False)
        self.assertEqual(captured["payload"]["format"], "json")
        self.assertEqual(captured["timeout"], 20.0)
        self.assertEqual(result["mode"], "ollama")
        self.assertTrue(result["answer"].startswith("Из доступного меню могу предложить:"))
        self.assertEqual(
            [entry["name"] for entry in result["recommendations"]],
            ["Roasted chicken bowl"],
        )

    def test_chat_request_limits_conversation_history(self):
        request = ChatRequest(
            customer_id=1,
            message="Recommend something",
            history=[{"role": "guest", "content": f"Message {index}"} for index in range(12)],
        )
        self.assertEqual(len(request.history), 12)

    def test_health_checks_database_connectivity(self):
        self.assertEqual(main.health(), {"status": "ok", "database": "ok"})
        with patch.object(main.engine, "connect", side_effect=OperationalError("SELECT 1", {}, Exception())):
            with self.assertRaises(HTTPException) as error:
                main.health()
        self.assertEqual(error.exception.status_code, 503)
        self.assertEqual(error.exception.detail, "Database unavailable")

    def test_demo_seed_can_be_disabled_without_deleting_schema_data(self):
        empty_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        previous_engine = main.engine
        previous_factory = main.SessionLocal
        factory = sessionmaker(bind=empty_engine, autoflush=False, autocommit=False)
        try:
            main.engine = empty_engine
            main.SessionLocal = factory
            main.seed_data(seed_demo_data=False)
            with factory() as db:
                self.assertEqual(db.query(main.Customer).count(), 0)
            self.assertTrue(inspect(empty_engine).has_table("customers"))
        finally:
            main.engine = previous_engine
            main.SessionLocal = previous_factory
            empty_engine.dispose()

    def test_daily_report_excludes_placed_orders_from_sales(self):
        baseline = main.daily_report(date.today(), self.db, self.staff)
        item = self.db.query(main.MenuItem).first()
        main.create_order(OrderCreate(customer_id=1, item_id=item.id), self.db, self.staff)

        report = main.daily_report(date.today(), self.db, self.staff)

        self.assertEqual(report["orders_count"], baseline["orders_count"] + 1)
        self.assertEqual(report["revenue"], baseline["revenue"])
        self.assertEqual(report["items_sold"], baseline["items_sold"])

    def test_legacy_menu_row_stays_unknown_until_allergen_data_is_audited(self):
        item = self.db.query(main.MenuItem).filter(main.MenuItem.name == "Lentil garden salad").one()
        item.allergen_info_complete = False
        self.db.commit()

        result = main.recommendations(customer_id=1, allergens="", diet="", db=self.db, account=self.staff)

        self.assertNotIn("Lentil garden salad", [entry["name"] for entry in result["items"]])

    def test_inventory_movements_are_validated_and_archiving_preserves_history(self):
        created = main.create_inventory_item(
            InventoryItemCreate(name="  Olive oil  ", unit="L", starting_quantity=5, low_stock_threshold=2, unit_cost=12.5),
            self.db,
            self.staff,
        )
        self.assertEqual(created["name"], "Olive oil")
        self.assertEqual(created["quantity"], 5)
        self.assertEqual(created["unit_cost"], 12.5)
        opening = self.db.query(main.StockMovement).filter_by(item_id=created["id"]).one()
        self.assertEqual(opening.reason, "Opening balance")

        movement = main.create_stock_movement(
            created["id"], StockMovementWrite(delta=-2, reason="Kitchen prep"), self.db, self.staff
        )
        self.assertEqual(movement["delta"], -2)
        self.assertEqual(
            next(
                item["quantity"]
                for item in main.get_inventory(self.db, self.staff)
                if item["id"] == created["id"]
            ),
            3,
        )
        updated_cost = main.update_inventory_item(
            created["id"],
            InventoryItemUpdate(name="Olive oil", unit="L", low_stock_threshold=2),
            self.db,
            self.staff,
        )
        self.assertEqual(updated_cost["unit_cost"], 12.5)
        with self.assertRaises(HTTPException) as below_zero:
            main.create_stock_movement(
                created["id"], StockMovementWrite(delta=-4, reason="Waste"), self.db, self.staff
            )
        self.assertEqual(below_zero.exception.status_code, 422)

        with self.assertRaises(HTTPException) as changed_unit:
            main.update_inventory_item(
                created["id"],
                InventoryItemUpdate(name="Olive oil", unit="ml", low_stock_threshold=1000),
                self.db,
                self.staff,
            )
        self.assertEqual(changed_unit.exception.status_code, 409)

        main.archive_inventory_item(created["id"], self.db, self.staff)
        self.assertNotIn(
            created["id"],
            [item["id"] for item in main.get_inventory(self.db, self.staff)],
        )
        self.assertEqual(self.db.query(main.StockMovement).filter_by(item_id=created["id"]).count(), 2)

    def test_recipe_costs_sales_usage_and_permission_filtered_analytics(self):
        with self.assertRaises(ValidationError):
            MenuRecipeWrite(ingredients=[
                RecipeIngredientWrite(inventory_item_id=1, quantity_per_serving=0.1),
                RecipeIngredientWrite(inventory_item_id=1, quantity_per_serving=0.2),
            ])
        menu_item = self.db.query(main.MenuItem).filter_by(name="Lentil garden salad").one()
        customer = self.db.query(main.Customer).first()
        ingredient = main.create_inventory_item(
            InventoryItemCreate(
                name="Recipe lentils", unit="kg", starting_quantity=8,
                low_stock_threshold=1, unit_cost=500,
            ),
            self.db,
            self.staff,
        )
        saved_recipe = main.update_menu_recipe(
            menu_item.id,
            MenuRecipeWrite(ingredients=[
                RecipeIngredientWrite(inventory_item_id=ingredient["id"], quantity_per_serving=0.2),
            ]),
            self.db,
            self.staff,
        )
        self.assertEqual(saved_recipe["estimated_food_cost_per_serving"], 100)
        self.assertEqual(saved_recipe["estimated_gross_profit_per_serving"], menu_item.price - 100)

        sold_at = datetime(2099, 4, 12, 12, tzinfo=timezone.utc)
        self.db.add_all([
            main.Order(
                customer_id=customer.id, item_id=menu_item.id, item_name=menu_item.name,
                quantity=2, total=menu_item.price * 2, status="Completed", created_at=sold_at,
            ),
            main.Order(
                customer_id=customer.id, item_id=None, item_name=menu_item.name,
                quantity=1, total=menu_item.price, status="Completed", created_at=sold_at,
            ),
        ])
        self.db.commit()
        period_start = date(2099, 4, 12)
        period_end = date(2099, 4, 12)
        report = restaurant_analytics.menu_analytics(
            self.db, period_start, period_end, "Asia/Almaty", "custom", can_view_sales=True
        )
        profitability = report["sales_analysis"]["recipe_based_profitability"]
        self.assertEqual(profitability["completed_units"], 3)
        self.assertEqual(profitability["costed_completed_units"], 3)
        self.assertTrue(profitability["is_complete_for_all_sales"])
        self.assertEqual(profitability["estimated_food_cost_at_current_costs"], 300)

        hidden_usage = restaurant_analytics.inventory_status(
            self.db, period_start, period_end, "Asia/Almaty", "custom", can_view_sales=False
        )
        visible_usage = restaurant_analytics.inventory_status(
            self.db, period_start, period_end, "Asia/Almaty", "custom", can_view_sales=True
        )
        self.assertIsNone(hidden_usage["recipe_estimated_sales_usage"])
        usage = visible_usage["recipe_estimated_sales_usage"]
        self.assertEqual(usage["order_coverage_percent"], 100)
        self.assertEqual(usage["ingredients"][0]["expected_quantity"], 0.6)
        self.assertEqual(self.db.query(main.InventoryItem).filter_by(id=ingredient["id"]).one().quantity, 8)

        cashier_finance = restaurant_analytics.finance_analytics(
            self.db, period_start, period_end, "Asia/Almaty", "custom"
        )
        manager_finance = restaurant_analytics.finance_analytics(
            self.db, period_start, period_end, "Asia/Almaty", "custom", include_recipe_costs=True
        )
        self.assertIsNone(cashier_finance["recipe_based_gross_profit_estimate"])
        self.assertEqual(
            manager_finance["recipe_based_gross_profit_estimate"]["estimated_gross_profit_for_costed_items"],
            menu_item.price * 3 - 300,
        )
        report = restaurant_analytics.business_report(
            self.db,
            period_start,
            period_end,
            "Asia/Almaty",
            "custom",
            {"orders", "menu", "inventory", "finance"},
        )
        self.assertFalse(any("No recipe-to-inventory mapping exists" in note for note in report["limitations"]))
        self.assertTrue(any("current ingredient costs" in note for note in report["limitations"]))
        chef_report = restaurant_analytics.business_report(
            self.db,
            period_start,
            period_end,
            "Asia/Almaty",
            "custom",
            {"menu", "inventory"},
        )
        self.assertIsNone(chef_report["modules"]["inventory"]["recipe_estimated_sales_usage"])
        self.assertIsNone(chef_report["modules"]["menu"]["sales_analysis"])

        main.update_inventory_item(
            ingredient["id"],
            InventoryItemUpdate(
                name="Recipe lentils", unit="kg", low_stock_threshold=1, unit_cost=None,
            ),
            self.db,
            self.staff,
        )
        incomplete = main.get_menu_recipe(menu_item.id, self.db, self.staff)
        self.assertIsNone(incomplete["estimated_food_cost_per_serving"])
        self.assertFalse(incomplete["cost_complete"])

        server = main.Account(
            email="server-recipe@example.test",
            password_hash=main.hash_password("server-password-for-tests"),
            role="staff",
            staff_profile=main.StaffProfile(
                full_name="Dining Server", staff_role="server",
            ),
        )
        self.db.add(server)
        self.db.commit()
        with self.assertRaises(HTTPException) as recipe_denied:
            main.get_menu_recipe(menu_item.id, self.db, server)
        self.assertEqual(recipe_denied.exception.status_code, 403)
    def test_expense_crud_and_finance_summary_use_completed_sales_only(self):
        baseline = main.finance_summary(date.today(), date.today(), self.db, self.staff)
        item = self.db.query(main.MenuItem).filter_by(name="Lentil garden salad").one()
        order = main.create_order(OrderCreate(customer_id=1, item_id=item.id, quantity=2), self.db, self.staff)
        main.update_order_status(order["id"], OrderStatusUpdate(status="Completed"), self.db, self.staff)
        expense = main.create_expense(
            ExpenseWrite(category="Produce", amount=1200, incurred_on=date.today(), notes="Weekly delivery"),
            self.db,
            self.staff,
        )
        self.assertEqual(expense["category"], "Produce")
        summary = main.finance_summary(date.today(), date.today(), self.db, self.staff)
        self.assertEqual(summary["revenue"], baseline["revenue"] + item.price * 2)
        self.assertEqual(summary["expenses"], 1200)
        self.assertEqual(summary["profit_before_tax"], baseline["revenue"] + item.price * 2 - 1200)

        updated = main.update_expense(
            expense["id"],
            ExpenseWrite(category="Produce", amount=1500, incurred_on=date.today()),
            self.db,
            self.staff,
        )
        self.assertEqual(updated["amount"], 1500)
        main.void_expense(expense["id"], self.db, self.staff)
        summary = main.finance_summary(date.today(), date.today(), self.db, self.staff)
        self.assertEqual(summary["expenses"], 0)
        self.assertEqual(summary["expense_items"], [])
        self.assertEqual(self.db.query(main.Expense).filter_by(id=expense["id"]).one().is_void, True)

        with self.assertRaises(HTTPException) as invalid_range:
            main.finance_summary(date.today(), date.today() - timedelta(days=1), self.db, self.staff)
        self.assertEqual(invalid_range.exception.status_code, 422)

    def test_staff_roles_and_settings_are_persisted_and_enforced(self):
        member = main.create_staff_member(
            StaffCreate(
                full_name="Kitchen Lead", email="chef@example.test",
                password="a-long-test-password", job_title="Chef", staff_role="chef",
            ),
            self.db,
            self.staff,
        )
        self.assertIn("inventory", member["permissions"])
        chef = self.db.query(main.Account).filter_by(id=member["account_id"]).one()
        with self.assertRaises(HTTPException) as finance_forbidden:
            main.finance_summary(date.today(), date.today(), self.db, chef)
        self.assertEqual(finance_forbidden.exception.status_code, 403)

        updated = main.update_staff_member(
            member["account_id"],
            StaffUpdate(full_name="Kitchen Lead", job_title="Sous chef", staff_role="chef", is_active=False),
            self.db,
            self.staff,
        )
        self.assertFalse(updated["is_active"])
        self.assertEqual(updated["job_title"], "Sous chef")

        with self.assertRaises(HTTPException) as self_demotion:
            main.update_staff_member(
                self.staff.id,
                StaffUpdate(full_name="Manager", job_title="", staff_role="server", is_active=True),
                self.db,
                self.staff,
            )
        self.assertEqual(self_demotion.exception.status_code, 409)

        self.assertFalse(main.get_restaurant_settings(self.db, self.staff)["configured"])
        saved = main.update_restaurant_settings(
            RestaurantSettingsWrite(
                name="  Test Restaurant ", address="1 Main St", currency="KZT",
                timezone="Asia/Almaty", opening_hours="Daily, 10:00–22:00",
            ),
            self.db,
            self.staff,
        )
        self.assertTrue(saved["configured"])
        self.assertEqual(saved["name"], "Test Restaurant")
        self.assertEqual(main.get_restaurant_settings(self.db, self.staff)["opening_hours"], "Daily, 10:00–22:00")

    def test_menu_image_upload_validates_type_and_removes_uploaded_file(self):
        item = self.db.query(main.MenuItem).filter_by(name="Lentil garden salad").one()
        original_upload_dir = main.UPLOAD_DIR
        png_signature = b"\x89PNG\r\n\x1a\n"

        def image_request(content: bytes, content_type: str):
            consumed = False

            async def receive():
                nonlocal consumed
                if consumed:
                    return {"type": "http.disconnect"}
                consumed = True
                return {"type": "http.request", "body": content, "more_body": False}

            scope = {
                "type": "http", "method": "POST", "path": "/", "headers": [
                    (b"content-type", content_type.encode("ascii")),
                ], "query_string": b"", "server": ("test", 80), "client": ("test", 1234),
                "scheme": "http", "http_version": "1.1",
            }
            return main.FastAPIRequest(scope, receive)

        try:
            with tempfile.TemporaryDirectory() as upload_dir:
                main.UPLOAD_DIR = Path(upload_dir)
                uploaded = asyncio.run(
                    main.upload_menu_image(item.id, image_request(png_signature, "image/png"), self.db, self.staff)
                )
                self.assertTrue(uploaded["image_url"].startswith("/uploads/"))
                stored_file = Path(upload_dir) / Path(uploaded["image_url"]).name
                self.assertTrue(stored_file.is_file())

                with self.assertRaises(HTTPException) as invalid_image:
                    asyncio.run(
                        main.upload_menu_image(item.id, image_request(b"not an image", "image/png"), self.db, self.staff)
                    )
                self.assertEqual(invalid_image.exception.status_code, 415)

                main.delete_menu_image(item.id, self.db, self.staff)
                self.assertFalse(stored_file.exists())
                self.assertIsNone(self.db.query(main.MenuItem).filter_by(id=item.id).one().image_url)
        finally:
            main.UPLOAD_DIR = original_upload_dir


if __name__ == "__main__":
    unittest.main()
