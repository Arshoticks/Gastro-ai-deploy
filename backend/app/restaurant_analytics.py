from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import Expense, InventoryItem, MenuItem, MenuRecipeIngredient, Order, RestaurantSettings, StockMovement

DEFAULT_TIMEZONE = "Asia/Almaty"
SUPPORTED_PERIODS = ("today", "yesterday", "this_week", "last_week", "this_month", "last_month")


def _timezone_name(db: Session) -> str:
    settings = db.query(RestaurantSettings).filter(RestaurantSettings.id == 1).first()
    return settings.timezone.strip() if settings and settings.timezone.strip() else DEFAULT_TIMEZONE


def _timezone(db: Session) -> tuple[str, ZoneInfo]:
    name = _timezone_name(db)
    try:
        return name, ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Restaurant time zone '{name}' is not available on this server.") from error


def _month_start(day: date) -> date:
    return date(day.year, day.month, 1)


def _previous_month_end(day: date) -> date:
    return _month_start(day) - timedelta(days=1)


def resolve_period(
    db: Session,
    period: str = "this_month",
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[date, date, str, str]:
    timezone_name, local_zone = _timezone(db)
    today = datetime.now(local_zone).date()
    if start_date is not None or end_date is not None:
        if start_date is None or end_date is None:
            raise ValueError("Provide both start_date and end_date for a custom period.")
        start, end = start_date, end_date
        period_label = "custom"
    elif period == "today":
        start = end = today
        period_label = period
    elif period == "yesterday":
        start = end = today - timedelta(days=1)
        period_label = period
    elif period == "this_week":
        start = today - timedelta(days=today.weekday())
        end = today
        period_label = period
    elif period == "last_week":
        end = today - timedelta(days=today.weekday() + 1)
        start = end - timedelta(days=6)
        period_label = period
    elif period == "this_month":
        start = _month_start(today)
        end = today
        period_label = period
    elif period == "last_month":
        end = _previous_month_end(today)
        start = _month_start(end)
        period_label = period
    else:
        raise ValueError("Unsupported reporting period.")

    if start > end:
        raise ValueError("start_date must be on or before end_date.")
    if end == date.max or (end - start).days > 366:
        raise ValueError("The reporting range cannot exceed 367 days.")
    return start, end, timezone_name, period_label


def previous_period(period: str, start: date, end: date) -> tuple[date, date]:
    if period == "today":
        previous = start - timedelta(days=1)
        return previous, previous
    if period == "yesterday":
        previous = start - timedelta(days=1)
        return previous, previous
    if period == "this_week":
        previous_start = start - timedelta(days=7)
        return previous_start, end - timedelta(days=7)
    if period == "last_week":
        previous_end = start - timedelta(days=1)
        return previous_end - timedelta(days=6), previous_end
    if period == "this_month":
        previous_end = _previous_month_end(start)
        previous_start = _month_start(previous_end)
        comparable_day = min(end.day, (previous_end - previous_start).days + 1)
        return previous_start, previous_start + timedelta(days=comparable_day - 1)
    if period == "last_month":
        previous_end = start - timedelta(days=1)
        return _month_start(previous_end), previous_end
    period_length = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    return previous_end - timedelta(days=period_length - 1), previous_end


def _utc_bounds(start: date, end: date, local_zone: ZoneInfo) -> tuple[datetime, datetime]:
    beginning = datetime.combine(start, time.min, tzinfo=local_zone).astimezone(timezone.utc)
    ending = datetime.combine(end + timedelta(days=1), time.min, tzinfo=local_zone).astimezone(timezone.utc)
    return beginning, ending


def _order_range(db: Session, start: date, end: date):
    _, local_zone = _timezone(db)
    beginning, ending = _utc_bounds(start, end, local_zone)
    return Order.created_at >= beginning, Order.created_at < ending


def _sum_or_zero(value: float | None) -> float:
    return round(float(value or 0), 2)


def _order_totals(db: Session, start: date, end: date) -> dict[str, int | float]:
    filters = _order_range(db, start, end)
    row = db.query(
        func.count(Order.id),
        func.coalesce(func.sum(Order.total), 0),
    ).filter(*filters, Order.status == "Completed").one()
    order_count = int(row[0] or 0)
    revenue = _sum_or_zero(row[1])
    return {
        "completed_orders": order_count,
        "revenue": revenue,
        "average_order_value": round(revenue / order_count, 2) if order_count else 0,
    }


def _recipe_data(db: Session) -> dict[int, dict]:
    rows = db.query(MenuRecipeIngredient, InventoryItem).join(
        InventoryItem, InventoryItem.id == MenuRecipeIngredient.inventory_item_id
    ).order_by(MenuRecipeIngredient.menu_item_id, MenuRecipeIngredient.id).all()
    recipes: dict[int, dict] = {}
    for recipe_line, inventory_item in rows:
        recipe = recipes.setdefault(
            recipe_line.menu_item_id,
            {"ingredients": [], "cost_complete": True, "cost_per_serving": 0.0},
        )
        unit_cost = inventory_item.unit_cost
        line_cost = (
            recipe_line.quantity_per_serving * float(unit_cost)
            if inventory_item.is_active and unit_cost is not None
            else None
        )
        if line_cost is None:
            recipe["cost_complete"] = False
        else:
            recipe["cost_per_serving"] += line_cost
        recipe["ingredients"].append({
            "inventory_item_id": inventory_item.id,
            "name": inventory_item.name,
            "unit": inventory_item.unit,
            "quantity_per_serving": float(recipe_line.quantity_per_serving),
            "unit_cost": unit_cost,
            "is_active": bool(inventory_item.is_active),
        })
    for recipe in recipes.values():
        if recipe["cost_complete"]:
            recipe["cost_per_serving"] = round(recipe["cost_per_serving"], 2)
        else:
            recipe["cost_per_serving"] = None
    return recipes


def _menu_id_for_order(
    item_id: int | None,
    item_name: str,
    menu_ids_by_name: dict[str, int],
) -> int | None:
    return item_id if item_id is not None else menu_ids_by_name.get(item_name.casefold())


def _expense_totals(db: Session, start: date, end: date) -> dict[str, int | float]:
    rows = db.query(
        Expense.category,
        func.count(Expense.id),
        func.coalesce(func.sum(Expense.amount), 0),
    ).filter(
        Expense.is_void.is_(False),
        Expense.incurred_on >= start,
        Expense.incurred_on <= end,
    ).group_by(Expense.category).all()
    categories = [
        {"category": category, "count": int(count), "amount": _sum_or_zero(amount)}
        for category, count, amount in rows
    ]
    categories.sort(key=lambda item: (-item["amount"], item["category"].lower()))
    return {
        "total": round(sum(item["amount"] for item in categories), 2),
        "count": sum(item["count"] for item in categories),
        "by_category": categories[:10],
    }


def _period_result(start: date, end: date, timezone_name: str, period: str) -> dict[str, str]:
    return {
        "label": period,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": timezone_name,
    }


def _restaurant_context(db: Session) -> dict[str, str]:
    settings = db.query(RestaurantSettings).filter(RestaurantSettings.id == 1).first()
    return {
        "name": settings.name if settings and settings.name else "Restaurant",
        "currency": settings.currency if settings and settings.currency else "KZT",
        "timezone": _timezone_name(db),
    }


def order_analytics(
    db: Session,
    start: date,
    end: date,
    timezone_name: str,
    period: str,
) -> dict:
    filters = _order_range(db, start, end)
    status_rows = db.query(Order.status, func.count(Order.id)).filter(*filters).group_by(Order.status).all()
    status_counts = {str(status): int(count) for status, count in status_rows}
    total_orders = sum(status_counts.values())
    completed = _order_totals(db, start, end)

    sales_rows = db.query(
        Order.item_id,
        Order.item_name,
        func.coalesce(func.sum(Order.quantity), 0),
        func.coalesce(func.sum(Order.total), 0),
    ).filter(
        *filters,
        Order.status == "Completed",
    ).group_by(Order.item_id, Order.item_name).all()
    menu_ids_by_name = {
        item_name.casefold(): item_id
        for item_id, item_name in db.query(MenuItem.id, MenuItem.name).all()
    }
    dish_sales: dict[str, dict[str, int | float | str]] = {}
    for item_id, item_name, units, sales in sales_rows:
        resolved_id = item_id if item_id is not None else menu_ids_by_name.get(item_name.casefold())
        key = f"id:{resolved_id}" if resolved_id is not None else f"name:{item_name.casefold()}"
        current = dish_sales.setdefault(
            key,
            {"item_id": resolved_id, "name": item_name, "units_sold": 0, "sales": 0.0},
        )
        current["units_sold"] = int(current["units_sold"]) + int(units or 0)
        current["sales"] = round(float(current["sales"]) + float(sales or 0), 2)
    top_dishes = sorted(
        dish_sales.values(),
        key=lambda item: (-int(item["units_sold"]), str(item["name"]).casefold()),
    )

    _, local_zone = _timezone(db)
    times = db.query(Order.created_at).filter(*filters).all()
    hourly_counts: Counter[int] = Counter()
    for (created_at,) in times:
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        hourly_counts[created_at.astimezone(local_zone).hour] += 1
    peak_hours = [
        {"hour": hour, "orders": count}
        for hour, count in sorted(hourly_counts.items(), key=lambda item: (-item[1], item[0]))[:3]
    ]
    trend_by_period: dict[str, dict[str, int | float]] = {}
    monthly_trend = (end - start).days >= 90
    completed_rows = db.query(
        Order.created_at, Order.total, Order.quantity
    ).filter(*filters, Order.status == "Completed").all()
    for created_at, total, quantity in completed_rows:
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        local_day = created_at.astimezone(local_zone).date()
        key = local_day.strftime("%Y-%m") if monthly_trend else local_day.isoformat()
        point = trend_by_period.setdefault(
            key, {"completed_orders": 0, "revenue": 0.0, "units_sold": 0}
        )
        point["completed_orders"] = int(point["completed_orders"]) + 1
        point["revenue"] = round(float(point["revenue"]) + float(total or 0), 2)
        point["units_sold"] = int(point["units_sold"]) + int(quantity or 0)
    trend = [
        {"period": key, **values}
        for key, values in sorted(trend_by_period.items())[-60:]
    ]

    return {
        "period": _period_result(start, end, timezone_name, period),
        "total_orders": total_orders,
        "completed_orders": completed["completed_orders"],
        "orders_by_status": status_counts,
        "recorded_revenue": completed["revenue"],
        "average_completed_order_value": completed["average_order_value"],
        "top_dishes": top_dishes[:10],
        "peak_order_hours_local": peak_hours,
        "sales_trend": {
            "granularity": "month" if monthly_trend else "day",
            "points": trend,
            "truncated": len(trend_by_period) > 60,
        },
        "restaurant": _restaurant_context(db),
        "data_notes": [
            "Revenue includes completed orders only; it is not a payment or cash-flow reconciliation.",
            "Historical rows without an item_id are grouped by their stored item name.",
        ],
    }


def menu_analytics(
    db: Session,
    start: date,
    end: date,
    timezone_name: str,
    period: str,
    can_view_sales: bool,
) -> dict:
    items = db.query(MenuItem).order_by(MenuItem.name).all()
    recipes = _recipe_data(db)
    prices = [float(item.price) for item in items]
    profitability_dishes = []
    for item in items:
        recipe = recipes.get(item.id)
        cost = recipe["cost_per_serving"] if recipe else None
        profitability_dishes.append({
            "item_id": item.id,
            "name": item.name,
            "menu_price": round(float(item.price), 2),
            "recipe_ingredient_count": len(recipe["ingredients"]) if recipe else 0,
            "estimated_food_cost_per_serving": cost,
            "estimated_gross_profit_per_serving": (
                round(float(item.price) - cost, 2) if cost is not None else None
            ),
            "estimated_gross_margin_percent": (
                round((float(item.price) - cost) / float(item.price) * 100, 2)
                if cost is not None and item.price > 0 else None
            ),
            "cost_complete": bool(recipe and recipe["cost_complete"]),
        })
    costable_dishes = sum(1 for dish in profitability_dishes if dish["cost_complete"])
    result = {
        "period": _period_result(start, end, timezone_name, period),
        "menu_item_count": len(items),
        "available_item_count": sum(1 for item in items if bool(item.available)),
        "price_statistics": {
            "minimum": round(min(prices), 2) if prices else None,
            "median": round(float(median(prices)), 2) if prices else None,
            "maximum": round(max(prices), 2) if prices else None,
        },
        "food_cost_or_profitability": {
            "basis": "Current ingredient unit costs multiplied by configured recipe quantities per serving",
            "costable_dish_count": costable_dishes,
            "dish_count": len(items),
            "dishes": profitability_dishes[:100],
        },
        "profitability_limitation": (
            "Per-serving gross margin is an estimate using current ingredient costs, not historical cost accounting. "
            "Dishes without complete recipes and costs cannot be assessed."
        ),
        "restaurant": _restaurant_context(db),
    }
    if not can_view_sales:
        result["sales_analysis"] = None
        result["sales_limitation"] = "This staff role does not have order analytics permission."
        return result

    filters = _order_range(db, start, end)
    rows = db.query(
        Order.item_id,
        Order.item_name,
        func.coalesce(func.sum(Order.quantity), 0),
        func.coalesce(func.sum(Order.total), 0),
    ).filter(*filters, Order.status == "Completed").group_by(Order.item_id, Order.item_name).all()
    menu_ids_by_name = {item.name.casefold(): item.id for item in items}
    sales_by_id: dict[int, dict[str, int | float | str]] = {}
    sales_by_name: dict[str, dict[str, int | float | str]] = {}
    for item_id, item_name, units, sales in rows:
        value = {"name": item_name, "units_sold": int(units or 0), "sales": _sum_or_zero(sales)}
        resolved_id = item_id if item_id is not None else menu_ids_by_name.get(item_name.casefold())
        if resolved_id is not None:
            existing = sales_by_id.setdefault(
                resolved_id, {"name": item_name, "units_sold": 0, "sales": 0.0}
            )
            existing["units_sold"] = int(existing["units_sold"]) + int(value["units_sold"])
            existing["sales"] = round(float(existing["sales"]) + float(value["sales"]), 2)
        else:
            existing = sales_by_name.setdefault(
                item_name.casefold(), {"name": item_name, "units_sold": 0, "sales": 0.0}
            )
            existing["units_sold"] = int(existing["units_sold"]) + int(units or 0)
            existing["sales"] = round(float(existing["sales"]) + float(sales or 0), 2)

    ranked = []
    for item in items:
        sale = sales_by_id.get(item.id)
        if sale is None:
            sale = sales_by_name.get(item.name.casefold(), {
                "name": item.name, "units_sold": 0, "sales": 0.0,
            })
        ranked.append({
            "item_id": item.id,
            "name": item.name,
            "category": item.category,
            "price": round(float(item.price), 2),
            "available": bool(item.available),
            "units_sold": int(sale["units_sold"]),
            "recorded_sales": round(float(sale["sales"]), 2),
            "estimated_food_cost_per_serving": (
                recipes[item.id]["cost_per_serving"]
                if item.id in recipes else None
            ),
            "estimated_gross_profit_per_serving": (
                round(float(item.price) - recipes[item.id]["cost_per_serving"], 2)
                if item.id in recipes and recipes[item.id]["cost_per_serving"] is not None
                else None
            ),
            "estimated_gross_margin_percent": (
                round(
                    (float(item.price) - recipes[item.id]["cost_per_serving"])
                    / float(item.price) * 100,
                    2,
                )
                if item.id in recipes
                and recipes[item.id]["cost_per_serving"] is not None
                and item.price > 0
                else None
            ),
        })
    with_sales = [item for item in ranked if item["units_sold"] > 0]
    top = sorted(with_sales, key=lambda item: (-item["units_sold"], item["name"].casefold()))
    low = sorted(with_sales, key=lambda item: (item["units_sold"], item["name"].casefold()))
    no_sales = [item for item in ranked if item["available"] and item["units_sold"] == 0]
    sales_units = costed_units = 0
    costed_revenue = estimated_food_cost = 0.0
    for item_id, item_name, units, sales in rows:
        sale_units = int(units or 0)
        sales_units += sale_units
        resolved_id = _menu_id_for_order(item_id, item_name, menu_ids_by_name)
        recipe = recipes.get(resolved_id) if resolved_id is not None else None
        if recipe and recipe["cost_complete"]:
            costed_units += sale_units
            costed_revenue += float(sales or 0)
            estimated_food_cost += float(recipe["cost_per_serving"]) * sale_units
    result["sales_analysis"] = {
        "basis": "Completed orders in the selected period",
        "top_sellers": top[:5],
        "lowest_selling_with_sales": low[:5],
        "available_items_without_completed_sales": no_sales[:10],
        "recipe_based_profitability": {
            "costed_completed_units": costed_units,
            "completed_units": sales_units,
            "unit_cost_coverage_percent": (
                round(costed_units / sales_units * 100, 2) if sales_units else None
            ),
            "revenue_for_costed_items": round(costed_revenue, 2),
            "estimated_food_cost_at_current_costs": round(estimated_food_cost, 2),
            "estimated_gross_profit_for_costed_items": round(costed_revenue - estimated_food_cost, 2),
            "is_complete_for_all_sales": costed_units == sales_units and sales_units > 0,
            "basis": "Current recipe quantities and current inventory unit costs; not historical COGS.",
        },
    }
    result["sales_limitation"] = (
        "Low or zero recorded sales in this period do not by themselves prove a dish is unpopular. "
        "Sales profitability is partial when some sold dishes lack complete current recipes or costs."
    )
    return result


def inventory_status(
    db: Session,
    start: date,
    end: date,
    timezone_name: str,
    period: str,
    can_view_sales: bool = False,
) -> dict:
    items = db.query(InventoryItem).filter(
        InventoryItem.is_active.is_(True)
    ).order_by(InventoryItem.name).all()
    low_stock = [
        {
            "name": item.name,
            "quantity": round(float(item.quantity), 3),
            "unit": item.unit,
            "low_stock_threshold": round(float(item.low_stock_threshold), 3),
        }
        for item in items
        if item.quantity <= item.low_stock_threshold
    ]
    _, local_zone = _timezone(db)
    beginning, ending = _utc_bounds(start, end, local_zone)
    movement_rows = db.query(
        InventoryItem.name,
        InventoryItem.unit,
        StockMovement.delta,
        StockMovement.reason,
        StockMovement.created_at,
    ).join(
        StockMovement, StockMovement.item_id == InventoryItem.id
    ).filter(
        InventoryItem.is_active.is_(True),
        StockMovement.created_at >= beginning,
        StockMovement.created_at < ending,
    ).order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(100).all()
    movements = [
        {
            "item": name,
            "delta": round(float(delta), 3),
            "unit": unit,
            "reason": reason,
            "created_at": (
                created_at.replace(tzinfo=timezone.utc)
                if created_at.tzinfo is None
                else created_at
            ).astimezone(local_zone).isoformat(),
        }
        for name, unit, delta, reason, created_at in movement_rows
    ]
    estimated_usage = None
    usage_limitation = "Sales-linked usage is hidden because this staff role cannot view order analytics."
    if can_view_sales:
        recipes = _recipe_data(db)
        menu_ids_by_name = {
            name.casefold(): item_id
            for item_id, name in db.query(MenuItem.id, MenuItem.name).all()
        }
        order_rows = db.query(Order.item_id, Order.item_name, Order.quantity).filter(
            Order.status == "Completed",
            *_order_range(db, start, end),
        ).all()
        usage_by_item: dict[int, dict[str, int | float | str]] = {}
        orders_with_recipe = 0
        orders_without_recipe = 0
        for item_id, item_name, order_quantity in order_rows:
            menu_item_id = _menu_id_for_order(item_id, item_name, menu_ids_by_name)
            recipe = recipes.get(menu_item_id) if menu_item_id is not None else None
            if not recipe:
                orders_without_recipe += 1
                continue
            orders_with_recipe += 1
            for ingredient in recipe["ingredients"]:
                inventory_id = ingredient["inventory_item_id"]
                entry = usage_by_item.setdefault(
                    inventory_id,
                    {
                        "name": ingredient["name"],
                        "unit": ingredient["unit"],
                        "expected_quantity": 0.0,
                        "is_active": ingredient["is_active"],
                    },
                )
                entry["expected_quantity"] = round(
                    float(entry["expected_quantity"])
                    + ingredient["quantity_per_serving"] * int(order_quantity),
                    3,
                )
        usage_limitation = (
            "Recipe-estimated usage multiplies completed-order quantities by the configured recipe. "
            "It is not a physical stock deduction; manual stock movements remain separate."
        )
        estimated_usage = {
            "orders_with_recipe": orders_with_recipe,
            "orders_without_recipe": orders_without_recipe,
            "order_coverage_percent": (
                round(orders_with_recipe / len(order_rows) * 100, 2)
                if order_rows else None
            ),
            "ingredients": sorted(
                usage_by_item.values(),
                key=lambda ingredient: str(ingredient["name"]).casefold(),
            )[:100],
        }
    return {
        "period": _period_result(start, end, timezone_name, period),
        "active_item_count": len(items),
        "low_stock_count": len(low_stock),
        "low_stock_items": low_stock[:30],
        "recent_stock_movements": movements,
        "recipe_estimated_sales_usage": estimated_usage,
        "purchase_recommendations": None,
        "purchase_limitation": (
            "Reorder targets and supplier lead times are not recorded. Low-stock items are alerts only; "
            "a purchase quantity cannot be safely estimated."
        ),
        "consumption_limitation": usage_limitation,
        "restaurant": _restaurant_context(db),
    }


def finance_analytics(
    db: Session,
    start: date,
    end: date,
    timezone_name: str,
    period: str,
    include_recipe_costs: bool = False,
) -> dict:
    current_orders = _order_totals(db, start, end)
    current_expenses = _expense_totals(db, start, end)
    previous_start, previous_end = previous_period(period, start, end)
    previous_orders = _order_totals(db, previous_start, previous_end)
    previous_expenses = _expense_totals(db, previous_start, previous_end)
    operating_result = round(
        float(current_orders["revenue"]) - float(current_expenses["total"]), 2
    )
    recipe_profitability = None
    if include_recipe_costs:
        menu_report = menu_analytics(
            db, start, end, timezone_name, period, can_view_sales=True
        )
        sales_analysis = menu_report["sales_analysis"]
        recipe_profitability = sales_analysis["recipe_based_profitability"]

    def change(current: float, previous: float) -> dict[str, float | None]:
        difference = round(current - previous, 2)
        percentage = round(difference / abs(previous) * 100, 2) if previous else None
        return {"amount": difference, "percent": percentage}

    return {
        "period": _period_result(start, end, timezone_name, period),
        "previous_period": _period_result(previous_start, previous_end, timezone_name, "comparison"),
        "revenue": current_orders["revenue"],
        "completed_orders": current_orders["completed_orders"],
        "average_completed_order_value": current_orders["average_order_value"],
        "recorded_expenses": current_expenses["total"],
        "expense_entry_count": current_expenses["count"],
        "expenses_by_category": current_expenses["by_category"],
        "operating_result_before_tax": operating_result,
        "comparison": {
            "revenue": change(float(current_orders["revenue"]), float(previous_orders["revenue"])),
            "recorded_expenses": change(float(current_expenses["total"]), float(previous_expenses["total"])),
            "operating_result_before_tax": change(
                operating_result,
                float(previous_orders["revenue"]) - float(previous_expenses["total"]),
            ),
        },
        "recipe_based_gross_profit_estimate": recipe_profitability,
        "cash_flow": None,
        "limitations": [
            (
                "Recipe-based gross-profit figures use current ingredient unit costs and are estimates, "
                "not historical cost-of-goods accounting."
                if include_recipe_costs
                else "Recipe-based gross-profit figures are omitted because this role cannot view menu and inventory costs."
            ),
            "Operating result is completed-order revenue less entered non-void expenses; it is not audited net income.",
            "Cash flow cannot be calculated because payment and expense settlement dates are not stored.",
        ],
        "restaurant": _restaurant_context(db),
    }


def business_report(
    db: Session,
    start: date,
    end: date,
    timezone_name: str,
    period: str,
    permissions: set[str],
) -> dict:
    report: dict = {
        "period": _period_result(start, end, timezone_name, period),
        "restaurant": _restaurant_context(db),
        "modules": {},
        "data_sources": [],
        "findings": [],
    }
    if "orders" in permissions:
        report["modules"]["orders"] = order_analytics(db, start, end, timezone_name, period)
        report["data_sources"].append("orders")
    if "menu" in permissions:
        report["modules"]["menu"] = menu_analytics(
            db, start, end, timezone_name, period, can_view_sales="orders" in permissions
        )
        report["data_sources"].append("menu")
    if "inventory" in permissions:
        report["modules"]["inventory"] = inventory_status(
            db, start, end, timezone_name, period, can_view_sales="orders" in permissions
        )
        report["data_sources"].append("inventory")
    if "finance" in permissions:
        report["modules"]["finance"] = finance_analytics(
            db,
            start,
            end,
            timezone_name,
            period,
            include_recipe_costs={"menu", "inventory"}.issubset(permissions),
        )
        report["data_sources"].append("finance")

    orders = report["modules"].get("orders")
    inventory = report["modules"].get("inventory")
    finance = report["modules"].get("finance")
    menu = report["modules"].get("menu")
    if orders and orders["top_dishes"]:
        top = orders["top_dishes"][0]
        report["findings"].append({
            "type": "sales",
            "text": (
                f"{top['name']} had the most recorded completed units "
                f"({top['units_sold']}) in the selected period."
            ),
        })
    if inventory and inventory["low_stock_count"]:
        report["findings"].append({
            "type": "inventory",
            "text": f"{inventory['low_stock_count']} active inventory item(s) are at or below their configured threshold.",
        })
    if finance:
        report["findings"].append({
            "type": "finance",
            "text": (
                f"Recorded operating result before tax was "
                f"{finance['operating_result_before_tax']} {finance['restaurant']['currency']}."
            ),
        })
    if menu and menu.get("sales_analysis") is None:
        report["findings"].append({
            "type": "limitation",
            "text": "Menu sales were omitted because this role cannot read order analytics.",
        })
    limitations = ["Only modules allowed by the signed-in staff role are included."]
    if menu:
        limitations.append(menu["profitability_limitation"])
        if menu["sales_limitation"]:
            limitations.append(menu["sales_limitation"])
    if inventory:
        limitations.extend([
            inventory["purchase_limitation"],
            inventory["consumption_limitation"],
        ])
    if finance:
        limitations.extend(finance["limitations"])
    report["limitations"] = list(dict.fromkeys(limitations))
    return report
