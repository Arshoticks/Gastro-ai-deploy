import logging
import os
import re
import threading
from typing import Any, Iterable

logger = logging.getLogger(__name__)

ALLERGEN_ALIASES = {
    "peanut": {"peanut", "peanuts", "groundnut", "groundnuts", "арахис", "арахиса"},
    "tree nut": {
        "tree nut", "tree nuts", "almond", "almonds", "cashew", "cashews", "walnut",
        "walnuts", "hazelnut", "hazelnuts", "pistachio", "pistachios",
        "pecan", "pecans", "macadamia", "орехи", "орех", "миндаль", "миндаля", "кешью", "фундук", "грецкие орехи",
    },
    "milk": {"milk", "cream", "butter", "cheese", "parmesan", "yogurt", "dairy", "молоко", "молока", "лактоза", "сливки", "сливок", "сливочный", "сливочное", "сыр", "сыра", "пармезан", "моцарелла", "чеддер", "йогурт", "сметана", "творог"},
    "egg": {"egg", "eggs", "яйцо", "яйца", "яиц"},
    "wheat": {"wheat", "gluten", "flour", "bread", "pasta", "noodle", "noodles", "пшеница", "пшеницы", "глютен", "мука", "муки", "булочка", "хлеб"},
    "soy": {"soy", "soya", "soybean", "соя", "соевый", "соевое"},
    "sesame": {"sesame", "tahini", "кунжут", "тахини"},
    "fish": {"fish", "salmon", "tuna", "cod", "рыба", "лосось", "тунец", "треска"},
    "shellfish": {"shellfish", "shrimp", "prawn", "crab", "lobster", "креветки", "краб", "лобстер"},
}

DIET_TAGS = {
    "vegan": {"vegan"},
    "vegetarian": {"vegan", "vegetarian"},
    "gluten free": {"gluten-free", "gluten free"},
    "pescatarian": {"vegan", "vegetarian", "pescatarian"},
    "halal": {"halal", "vegan"},
    "keto": {"keto"},
    "low carb": {"low-carb", "low carb", "keto"},
    "high protein": {"high-protein", "high protein"},
}

REQUEST_INGREDIENTS = {
    "chicken": ("chicken", "куриц", "тауық"),
    "rice": ("rice", "рис", "рисом", "рисе", "рису", "рисов", "күріш"),
    "vegetables": ("vegetable", "veggie", "овощ"),
}
INGREDIENT_GROUPS = {
    "chicken": ("chicken", "куриц", "тауық"),
    "rice": ("rice", "рис", "рисом", "рисе", "рису", "рисов", "күріш"),
    "vegetables": (
        "vegetable", "veggie", "spinach", "carrot", "broccoli", "tomato",
        "pepper", "onion", "pea", "corn", "lettuce", "cucumber", "cabbage",
        "zucchini", "potato", "eggplant", "kale", "шпинат", "морков",
        "брокколи", "помидор", "перец", "лук", "горошек", "кукуруз",
        "салат", "огур", "капуст", "кабач", "картоф", "баклажан",
    ),
}
_NEGATION_TERMS = {"avoid", "exclude", "excluding", "no", "not", "without", "без", "не"}

_semantic_model: Any = None
_semantic_model_checked = False
_semantic_lock = threading.Lock()


def _values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, Iterable):
        return [str(part).strip() for part in value if str(part).strip()]
    return []


def _normal(value: str) -> str:
    return re.sub(r"[^\w]+", " ", value.lower(), flags=re.UNICODE).replace("_", " ").strip()


def _contains_term(tokens: list[str], term: str) -> bool:
    return any(token == term or (len(term) >= 4 and token.startswith(term)) for token in tokens)


def ingredient_group_constraints(query: str) -> tuple[list[str], list[str]]:
    tokens = _normal(query).split()
    required = []
    excluded = []
    for group, terms in REQUEST_INGREDIENTS.items():
        positive = False
        negative = False
        for index, token in enumerate(tokens):
            if not any(token == term or (len(term) >= 4 and token.startswith(term)) for term in terms):
                continue
            preceding = tokens[max(0, index - 3):index]
            if any(term in preceding for term in _NEGATION_TERMS):
                negative = True
                continue
            if "don" in preceding and "t" in preceding:
                negative = True
                continue
            positive = True
        if positive:
            required.append(group)
        if negative:
            excluded.append(group)
    return required, excluded


def _has_ingredient_groups(item: Any, groups: list[str]) -> bool:
    ingredients = _normal(" ".join(_values(getattr(item, "ingredients", "")))).split()
    return all(
        any(_contains_term(ingredients, alias) for alias in INGREDIENT_GROUPS[group])
        for group in groups
    )


def _terms(value: Any) -> set[str]:
    return {_normal(part) for part in _values(value) if _normal(part)}


def _expanded_terms(value: Any) -> set[str]:
    terms = _terms(value)
    expanded = set(terms)
    for canonical, aliases in ALLERGEN_ALIASES.items():
        if terms.intersection({_normal(alias) for alias in aliases} | {canonical}):
            expanded.update(_normal(alias) for alias in aliases)
            expanded.add(canonical)
    return expanded


def allergens_blocked(customer: Any, item: Any, extra_allergens: Any = None) -> bool:
    declared = _values(getattr(customer, "allergies", ""))
    declared.extend(_values(extra_allergens))
    if not declared:
        return False

    if not getattr(item, "allergen_info_complete", False):
        return True

    forbidden = _expanded_terms(declared)
    item_text = _normal(
        " ".join(
            part
            for field in ("allergens", "ingredients")
            for part in _values(getattr(item, field, ""))
        )
    )
    return any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", item_text)
        for term in forbidden
    )


def assess_compatibility(customer: Any, item: Any) -> dict[str, Any]:
    """Explain profile conflicts without presenting incomplete food data as safe."""
    reasons: list[str] = []
    ingredients = _values(getattr(item, "ingredients", ""))
    complete = bool(getattr(item, "allergen_info_complete", False)) and bool(ingredients)
    allergies = _values(getattr(customer, "allergies", ""))
    declared_text = _normal(" ".join(ingredients + _values(getattr(item, "allergens", ""))))
    allergen_matches: list[dict[str, Any]] = []
    for allergy in allergies:
        aliases = _expanded_terms([allergy])
        if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", declared_text) for term in aliases):
            reasons.append(f"Contains or declares {allergy}")
            sources = [ingredient for ingredient in ingredients if any(
                re.search(rf"(?<!\w){re.escape(term)}(?!\w)", _normal(ingredient)) for term in aliases
            )]
            allergen_matches.append({"allergen": allergy, "ingredients": sources})

    diet = _normal(getattr(customer, "diet", ""))
    tags = _terms(getattr(item, "diet_tags", ""))
    if diet in DIET_TAGS and not tags.intersection(DIET_TAGS[diet]):
        reasons.append(f"{getattr(customer, 'diet', '')} diet is not confirmed for this dish")

    ingredient_text = _normal(" ".join(ingredients))
    for disliked in _values(getattr(customer, "disliked_ingredients", "")):
        if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", ingredient_text)
               for term in _expanded_terms([disliked])):
            reasons.append(f"Contains an ingredient you avoid: {disliked}")

    budget = getattr(customer, "budget_max", None)
    if budget is not None and getattr(item, "price", 0) > budget:
        reasons.append(f"Above your budget of {budget:g}")
    if int(getattr(item, "spice_level", 0) or 0) > int(getattr(customer, "spice_level", 1) or 0):
        reasons.append("Spicier than your preferred level")

    if reasons:
        return {"status": "check", "reasons": reasons, "information_complete": complete,
                "allergen_matches": allergen_matches}
    if not complete:
        return {"status": "unknown", "reasons": ["Information unavailable — ask restaurant staff"], "information_complete": False}
    matches = ["No conflicts found in the declared ingredients"]
    if diet in DIET_TAGS:
        matches.append(f"Matches your {getattr(customer, 'diet', '')} preference")
    if budget is not None:
        matches.append("Within your budget")
    return {"status": "match", "reasons": matches, "information_complete": True}


def _semantic_scores(profile_text: str, items: list[Any]) -> dict[int, float]:
    global _semantic_model, _semantic_model_checked
    model_path = os.getenv("SENTENCE_TRANSFORMER_MODEL", "").strip()
    if not model_path:
        return {}

    with _semantic_lock:
        if not _semantic_model_checked:
            _semantic_model_checked = True
            if not os.path.isdir(model_path):
                logger.warning("Local sentence-transformer model directory not found: %s", model_path)
                return {}
            try:
                from sentence_transformers import SentenceTransformer

                _semantic_model = SentenceTransformer(model_path, local_files_only=True)
            except (ImportError, OSError, RuntimeError, ValueError):
                logger.warning("Local sentence-transformer could not be loaded; using rule-based ranking", exc_info=True)
                return {}

    if _semantic_model is None:
        return {}
    try:
        texts = [
            " ".join(
                str(getattr(item, field, "") or "")
                for field in ("name", "category", "description", "ingredients", "cuisine", "diet_tags")
            )
            for item in items
        ]
        import numpy as np

        vectors = _semantic_model.encode([profile_text, *texts], normalize_embeddings=True)
        similarities = np.dot(vectors[1:], vectors[0])
        return {int(item.id): float(score) for item, score in zip(items, similarities)}
    except (ImportError, OSError, RuntimeError, ValueError):
        logger.warning("Local semantic search failed; using rule-based ranking", exc_info=True)
        return {}


class RecommendationEngine:
    def rank(
        self,
        customer: Any,
        items: list[Any],
        orders: list[Any] | None = None,
        query: str = "",
        extra_allergens: Any = None,
    ) -> list[dict[str, Any]]:
        orders = orders or []
        allergies = _values(getattr(customer, "allergies", ""))
        diet = _normal(getattr(customer, "diet", ""))
        normalized_query = _normal(query)
        required_ingredients, excluded_ingredients = ingredient_group_constraints(query)
        requested_diet = next(
            (candidate for candidate in ("vegan", "vegetarian", "gluten free") if candidate in normalized_query),
            "",
        )
        cuisines = _terms(getattr(customer, "cuisine_preferences", ""))
        favorites = _terms(getattr(customer, "favorite_dishes", ""))
        dislikes = _expanded_terms(getattr(customer, "disliked_ingredients", ""))
        history: dict[str, list[Any]] = {}
        for order in orders:
            key = str(getattr(order, "item_id", None) or _normal(getattr(order, "item_name", "")))
            if key and key != "none":
                history.setdefault(key, []).append(order)

        profile_text = " ".join(
            [
                str(getattr(customer, "diet", "") or ""),
                " ".join(_values(getattr(customer, "cuisine_preferences", ""))),
                " ".join(_values(getattr(customer, "favorite_dishes", ""))),
                str(getattr(customer, "notes", "") or ""),
                query,
            ]
        )
        semantic = _semantic_scores(profile_text, items)
        rated_items = {
            str(getattr(order, "item_id", None) or _normal(getattr(order, "item_name", "")))
            for order in orders
            if getattr(order, "rating", None) is not None and int(order.rating) >= 4
        }
        maximum = getattr(customer, "budget_max", None)
        minimum = getattr(customer, "budget_min", None)
        price_match = re.search(
            r"\b(?:under|below|less than|up to|no more than|до|не дороже)\s*(?:kzt)?\s*([\d,]+)",
            query,
            re.IGNORECASE,
        )
        requested_price = float(price_match.group(1).replace(",", "")) if price_match else None
        score_maximums = [value for value in (maximum, requested_price) if value is not None]
        score_maximum = min(score_maximums) if score_maximums else None
        wants_mild = any(term in normalized_query for term in ("mild", "not spicy", "no spice", "неострое", "неострый"))
        wants_spicy = not wants_mild and any(
            term in normalized_query for term in ("spicy", "hot", "острый", "острое", "острая")
        )
        preferred_spice = int(getattr(customer, "spice_level", 1) or 0)
        query_terms = {
            term for term in _normal(query).split()
            if len(term) > 2 and term not in {"with", "the", "for", "and", "what", "does", "have"}
        }

        ranked: list[dict[str, Any]] = []
        for item in items:
            if not getattr(item, "available", True):
                continue
            if assess_compatibility(customer, item)["status"] != "match":
                continue
            if allergens_blocked(customer, item, extra_allergens):
                continue
            if not _has_ingredient_groups(item, required_ingredients):
                continue
            if excluded_ingredients and _has_ingredient_groups(item, excluded_ingredients):
                continue
            if requested_price is not None and item.price > requested_price:
                continue

            tags = _terms(getattr(item, "diet_tags", ""))
            diet_constraint = requested_diet or diet
            if diet_constraint in DIET_TAGS and not tags.intersection(DIET_TAGS[diet_constraint]):
                continue

            ingredient_text = _normal(" ".join(_values(getattr(item, "ingredients", ""))))
            if any(
                re.search(rf"(?<!\w){re.escape(term)}(?!\w)", ingredient_text)
                for term in dislikes
            ):
                continue

            score = 0.0
            reasons: list[str] = []
            if allergies:
                reasons.append("No listed conflict with saved allergies")
            item_id = int(item.id)
            item_name = _normal(getattr(item, "name", ""))
            item_cuisine = _normal(getattr(item, "cuisine", ""))
            if requested_diet:
                reasons.append(f"Matches your {requested_diet} request")
            if cuisines and item_cuisine in cuisines:
                score += 3
                reasons.append("Matches your preferred cuisine")
            elif item_cuisine and item_cuisine in normalized_query:
                score += 3
                reasons.append("Matches the cuisine you asked for")

            if minimum is not None and item.price < minimum:
                score += max(-3, 1 - (minimum - item.price) / max(minimum, 1) * 4)
            elif minimum is not None or score_maximum is not None:
                score += 2
                reasons.append("Fits your requested budget" if requested_price is not None else "Fits your budget")
            if score_maximum is not None and item.price > score_maximum:
                score -= min(5, 2 + (item.price - score_maximum) / max(score_maximum, 1) * 3)

            spice = int(getattr(item, "spice_level", 0) or 0)
            spice_distance = abs(preferred_spice - spice)
            if spice_distance == 0:
                score += 2
                reasons.append("Matches your preferred spice level")
            else:
                score += max(-2, 1 - spice_distance)
            if wants_spicy and spice >= 2:
                score += 3
                reasons.append("Matches your request for a spicy dish")
            elif wants_mild and spice <= 1:
                score += 3
                reasons.append("Matches your request for a mild dish")

            matching_favorites = [favorite for favorite in favorites if favorite in item_name]
            if matching_favorites:
                score += 4
                reasons.append("One of your favorite dishes")

            matching_query = query_terms.intersection(
                _normal(
                    " ".join(
                        [
                            item_name,
                            str(getattr(item, "description", "")),
                            str(getattr(item, "ingredients", "")),
                            str(getattr(item, "category", "")),
                            str(getattr(item, "cuisine", "")),
                            str(getattr(item, "diet_tags", "")),
                        ]
                    )
                ).split()
            )
            if matching_query:
                score += min(3, len(matching_query))
                reasons.append("Matches your request")

            order_key = str(item_id)
            prior_orders = history.get(order_key, history.get(item_name, []))
            if prior_orders:
                score += min(3, sum(int(getattr(order, "quantity", 1) or 1) for order in prior_orders))
                reasons.append("Based on your order history")
                if order_key in rated_items or item_name in rated_items:
                    score += 3
                    reasons.append("You rated this dish highly")
                ratings = [int(order.rating) for order in prior_orders if getattr(order, "rating", None) is not None]
                if ratings and sum(ratings) / len(ratings) <= 2:
                    score -= 5

            if item_id in semantic:
                score += max(-1, min(2, semantic[item_id] * 2))

            ranked.append(
                {
                    "item": item,
                    "score": round(score, 2),
                    "reasons": reasons or ["A good match for your saved profile"],
                    "allergen_info_complete": bool(getattr(item, "allergen_info_complete", False)),
                    "semantic_used": item_id in semantic,
                }
            )

        ranked.sort(key=lambda result: (-result["score"], result["item"].name.lower()))
        return ranked


recommendation_engine = RecommendationEngine()
