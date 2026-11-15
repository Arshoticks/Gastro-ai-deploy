from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy.orm import Session

from .restaurant_analytics import (
    SUPPORTED_PERIODS,
    business_report,
    finance_analytics,
    inventory_status,
    menu_analytics,
    order_analytics,
    resolve_period,
)

PeriodName = Literal["today", "yesterday", "this_week", "last_week", "this_month", "last_month"]


class PeriodArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: PeriodName = "this_month"
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_custom_range(self) -> "PeriodArguments":
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Provide both start_date and end_date.")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date.")
        if self.start_date and self.end_date and (self.end_date - self.start_date).days > 366:
            raise ValueError("The reporting range cannot exceed 367 days.")
        return self


_TOOL_ACCESS = {
    "get_order_analytics": {"orders"},
    "get_menu_analytics": {"menu"},
    "get_inventory_status": {"inventory"},
    "get_finance_analytics": {"finance"},
}
_TOOL_LABELS = {
    "get_business_report": "Orders, menu, inventory, and finance",
    "get_order_analytics": "Orders and sales",
    "get_menu_analytics": "Menu and sales",
    "get_inventory_status": "Inventory and stock movements",
    "get_finance_analytics": "Finance and expenses",
}
_TOOL_DESCRIPTIONS = {
    "get_business_report": (
        "Build a cross-module restaurant report for the requested period. "
        "Only modules allowed by the current staff role are included."
    ),
    "get_order_analytics": (
        "Read order counts by status, completed revenue, average completed order value, "
        "best-selling dishes, and peak local ordering hours."
    ),
    "get_menu_analytics": (
        "Read actual menu prices and completed sales. For dishes with complete recipes and current "
        "ingredient unit costs, calculate explicitly labeled current-cost gross-margin estimates."
    ),
    "get_inventory_status": (
        "Read current active stock, low-stock thresholds, manual stock movements, and, if the staff "
        "role also has order permission, recipe-estimated ingredient usage from completed sales. "
        "Do not claim estimated usage is a physical stock deduction."
    ),
    "get_finance_analytics": (
        "Calculate completed-order revenue, recorded non-void expenses, operating result "
        "before tax, expense categories, and comparison with the prior period. When role permissions "
        "allow, include recipe-based gross-profit estimates at current ingredient costs, clearly labeled "
        "as non-historical estimates."
    ),
}


def _period_schema() -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "period": {
                "type": "string",
                "enum": list(SUPPORTED_PERIODS),
                "description": "Use a named period unless the user supplied explicit dates.",
            },
            "start_date": {"type": "string", "format": "date"},
            "end_date": {"type": "string", "format": "date"},
        },
    }


def allowed_tool_names(permissions: set[str]) -> set[str]:
    names = {
        name for name, required in _TOOL_ACCESS.items()
        if required.issubset(permissions)
    }
    if permissions.intersection({"orders", "menu", "inventory", "finance"}):
        names.add("get_business_report")
    return names


def tool_definitions(permissions: set[str]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": _TOOL_DESCRIPTIONS[name],
                "parameters": _period_schema(),
            },
        }
        for name in (
            "get_business_report",
            "get_order_analytics",
            "get_menu_analytics",
            "get_inventory_status",
            "get_finance_analytics",
        )
        if name in allowed_tool_names(permissions)
    ]


def tool_label(name: str) -> str:
    return _TOOL_LABELS.get(name, "Restaurant data")


def execute_tool(name: str, arguments: object, db: Session, permissions: set[str]) -> dict:
    if name not in allowed_tool_names(permissions):
        raise PermissionError("This data tool is not available to the current staff role.")
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object.")
    parsed = PeriodArguments.model_validate(arguments)
    start, end, timezone_name, period = resolve_period(
        db,
        parsed.period,
        parsed.start_date,
        parsed.end_date,
    )
    if name == "get_order_analytics":
        return order_analytics(db, start, end, timezone_name, period)
    if name == "get_menu_analytics":
        return menu_analytics(
            db, start, end, timezone_name, period, can_view_sales="orders" in permissions
        )
    if name == "get_inventory_status":
        return inventory_status(
            db, start, end, timezone_name, period, can_view_sales="orders" in permissions
        )
    if name == "get_finance_analytics":
        return finance_analytics(
            db,
            start,
            end,
            timezone_name,
            period,
            include_recipe_costs={"menu", "inventory"}.issubset(permissions),
        )
    if name == "get_business_report":
        return business_report(db, start, end, timezone_name, period, permissions)
    raise ValueError("Unknown restaurant data tool.")
