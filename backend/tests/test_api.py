import asyncio
import json
import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("AUTH_SECRET_KEY", "unit-test-session-signing-key-with-at-least-32-bytes")

from app import database, main
from app.schemas import ChatRequest, GuestRegistration, LoginRequest, OrderCreate, PreferencesUpdate, RatingUpdate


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
        self.assertIn("rating", columns["orders"])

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
                main.chat(ChatRequest(customer_id=1, message="I would like something Mediterranean"), self.db, self.staff)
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


if __name__ == "__main__":
    unittest.main()
