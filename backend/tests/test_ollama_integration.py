import asyncio
import os
import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ollama_restaurant
from app.database import Base
from app.models import Customer, MenuItem, Order, RestaurantSettings
from app.ollama_restaurant import ask_restaurant_assistant, ollama_status


@unittest.skipUnless(
    os.getenv("RUN_OLLAMA_INTEGRATION") == "1",
    "Set RUN_OLLAMA_INTEGRATION=1 to test against a live Ollama server.",
)
class OllamaIntegrationTests(unittest.TestCase):
    def test_staff_assistant_uses_live_ollama_with_database_tool_data(self):
        previous_status_cache = ollama_restaurant._status_cache
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        try:
            Base.metadata.create_all(engine)
            session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            with session_factory() as db:
                customer = Customer(name="Integration guest", email="integration@example.test")
                item = MenuItem(
                    name="Integration special",
                    category="Main",
                    description="Integration-test dish",
                    ingredients="rice",
                    allergens="",
                    diet_tags="",
                    price=1234,
                    available=1,
                    cuisine="Test",
                    spice_level=0,
                    allergen_info_complete=True,
                )
                db.add_all([
                    customer,
                    item,
                    RestaurantSettings(id=1, name="Integration restaurant", currency="KZT", timezone="UTC"),
                ])
                db.flush()
                db.add(Order(
                    customer_id=customer.id,
                    item_id=item.id,
                    item_name=item.name,
                    quantity=2,
                    total=2468,
                    status="Completed",
                    created_at=datetime.now(timezone.utc),
                ))
                db.commit()

                status = ollama_status(force_refresh=True)
                self.assertTrue(status["available"], status)
                result = asyncio.run(ask_restaurant_assistant(
                    "Use the order analytics tool for today and report the completed-order revenue.",
                    [],
                    db,
                    {"orders"},
                ))

            self.assertEqual(result["mode"], "ollama")
            self.assertIn("Orders and sales", result["data_sources"])
            self.assertTrue(result["answer"].strip())
        finally:
            ollama_restaurant._status_cache = previous_status_cache
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
