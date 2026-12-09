import unittest
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from app.recommendations import RecommendationEngine, allergens_blocked, assess_compatibility


def customer(**overrides):
    values = {
        "allergies": "",
        "diet": "No restriction",
        "cuisine_preferences": "",
        "favorite_dishes": "",
        "disliked_ingredients": "",
        "budget_min": None,
        "budget_max": None,
        "spice_level": 1,
        "notes": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def dish(identifier, **overrides):
    values = {
        "id": identifier,
        "name": f"Dish {identifier}",
        "category": "Mains",
        "description": "",
        "ingredients": "rice, herbs",
        "allergens": "",
        "diet_tags": "vegan,vegetarian,gluten-free",
        "price": 2500,
        "available": True,
        "cuisine": "Mediterranean",
        "spice_level": 1,
        "allergen_info_complete": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class RecommendationEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = RecommendationEngine()

    def test_compatibility_explains_conflicts_and_fails_closed(self):
        profile = customer(allergies="milk", diet="Vegan", budget_max=3000, spice_level=1)
        flagged = dish(1, ingredients="rice, cheese", allergens="milk", diet_tags="vegetarian", price=4000, spice_level=3)
        result = assess_compatibility(profile, flagged)
        self.assertEqual(result["status"], "check")
        self.assertTrue(any("milk" in reason for reason in result["reasons"]))
        self.assertEqual(result["allergen_matches"], [{"allergen": "milk", "ingredients": ["cheese"]}])
        self.assertTrue(any("budget" in reason for reason in result["reasons"]))
        self.assertEqual(assess_compatibility(customer(), dish(2, ingredients="", allergen_info_complete=False))["status"], "unknown")
        self.assertEqual(assess_compatibility(customer(), dish(3))["status"], "match")

    def test_custom_allergy_is_checked_against_declared_ingredients(self):
        profile = customer(allergies="kiwi")
        self.assertEqual(assess_compatibility(profile, dish(1, ingredients="kiwi, rice"))["status"], "check")

    def test_milk_allergy_explains_russian_dairy_ingredient(self):
        result = assess_compatibility(customer(allergies="milk"), dish(1, ingredients="шоколад, сливки, ягоды"))
        self.assertEqual(result["status"], "check")
        self.assertEqual(result["allergen_matches"], [{"allergen": "milk", "ingredients": ["сливки"]}])

    def test_declared_allergen_is_a_hard_exclusion_in_ingredients_and_allergens(self):
        profile = customer(allergies="peanuts")
        contaminated = dish(1, ingredients="rice, peanut butter")
        declared = dish(2, allergens="peanuts")

        self.assertTrue(allergens_blocked(profile, contaminated))
        self.assertTrue(allergens_blocked(profile, declared))
        self.assertEqual(self.engine.rank(profile, [contaminated, declared]), [])

    def test_incomplete_allergen_information_fails_closed_for_allergic_guest(self):
        profile = customer(allergies="milk")
        unknown = dish(1, allergen_info_complete=False)

        self.assertTrue(allergens_blocked(profile, unknown))
        self.assertEqual(self.engine.rank(profile, [unknown]), [])

    def test_known_menu_item_without_matching_allergen_remains_eligible(self):
        profile = customer(allergies="peanuts")
        safe = dish(1, ingredients="rice, greens", allergens="")

        self.assertFalse(allergens_blocked(profile, safe))
        self.assertEqual(len(self.engine.rank(profile, [safe])), 1)

    def test_dietary_restriction_is_enforced_before_ranking(self):
        profile = customer(diet="Vegan")
        vegan = dish(1, diet_tags="vegan,gluten-free")
        vegetarian_only = dish(2, diet_tags="vegetarian")

        self.assertEqual([entry["item"].id for entry in self.engine.rank(profile, [vegan, vegetarian_only])], [1])

    def test_profile_history_favorites_budget_and_spice_change_ranking(self):
        profile = customer(
            cuisine_preferences="Italian",
            favorite_dishes="Dish 1",
            budget_max=3000,
            spice_level=2,
        )
        preferred = dish(1, name="Dish 1", cuisine="Italian", price=2800, spice_level=2)
        other = dish(2, name="Dish 2", cuisine="Asian", price=5000, spice_level=0)
        order = SimpleNamespace(item_id=1, item_name="Dish 1", quantity=2, rating=5)

        ranked = self.engine.rank(profile, [other, preferred], [order])

        self.assertEqual(ranked[0]["item"].id, 1)
        self.assertIn("You rated this dish highly", ranked[0]["reasons"])

    def test_chat_request_can_filter_diet_cuisine_and_explicit_budget(self):
        profile = customer()
        requested = dish(1, name="Italian greens", cuisine="Italian", price=2900, diet_tags="vegan")
        not_vegan = dish(2, name="Italian cheese plate", cuisine="Italian", price=2800, diet_tags="vegetarian")
        over_budget = dish(3, name="Asian vegetables", cuisine="Asian", price=3200, diet_tags="vegan")

        ranked = self.engine.rank(
            profile,
            [requested, not_vegan, over_budget],
            query="vegan Italian under 3,000",
        )

        self.assertEqual([entry["item"].id for entry in ranked], [1])
        self.assertIn("Matches your vegan request", ranked[0]["reasons"])

    def test_disliked_ingredient_is_excluded(self):
        profile = customer(disliked_ingredients="cilantro")
        dish_with_cilantro = dish(1, ingredients="rice, cilantro leaves")

        self.assertEqual(self.engine.rank(profile, [dish_with_cilantro]), [])

    def test_request_allergen_is_applied_even_without_saved_allergies(self):
        profile = customer()
        peanut_dish = dish(1, ingredients="rice, peanuts")

        self.assertTrue(allergens_blocked(profile, peanut_dish, ["peanuts"]))
        self.assertEqual(self.engine.rank(profile, [peanut_dish], extra_allergens=["peanuts"]), [])

    def test_missing_local_semantic_model_falls_back_to_rules(self):
        profile = customer()
        item = dish(1)
        missing_model_path = os.path.join(tempfile.gettempdir(), "gasto-missing-local-model")
        with patch.dict(os.environ, {"SENTENCE_TRANSFORMER_MODEL": missing_model_path}):
            ranked = self.engine.rank(profile, [item])

        self.assertEqual([entry["item"].id for entry in ranked], [1])
        self.assertFalse(ranked[0]["semantic_used"])


if __name__ == "__main__":
    unittest.main()
