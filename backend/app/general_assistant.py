"""Optional general questions for Gastro AI, separate from menu safety decisions."""

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def answer_general_question(message: str, history: list[dict[str, str]]) -> str | None:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return None

    turns = []
    for turn in history[-8:]:
        role = "assistant" if turn.get("role") == "gasto" else "user"
        content = turn.get("content", "")
        if isinstance(content, str) and content.strip():
            turns.append({"role": role, "content": content[:1000]})
    turns.append({"role": "user", "content": message[:1000]})

    payload = json.dumps({
        "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        "instructions": (
            "You are Gastro AI. Answer the user's general question clearly in the same language. "
            "You do not have access to a restaurant's actual menu, ingredients, prices, "
            "allergen controls, or personal profile here. Never invent those details or claim "
            "that food is safe for an allergy. If asked about restaurant-specific facts, "
            "say they require verified restaurant data."
        ),
        "input": turns,
        "max_output_tokens": 500,
        "store": False,
    }).encode("utf-8")
    request = Request(
        "https://api.openai.com/v1/responses", data=payload, method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=18) as response:
            result = json.loads(response.read().decode("utf-8"))
        fragments = [
            content.get("text", "")
            for item in result.get("output", []) if item.get("type") == "message"
            for content in item.get("content", []) if content.get("type") == "output_text"
        ]
        answer = "\n".join(part for part in fragments if isinstance(part, str) and part.strip()).strip()
        return answer[:3000] or None
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, TypeError, KeyError, AttributeError):
        logger.warning("General assistant provider failed; falling back to local help", exc_info=True)
        return None
