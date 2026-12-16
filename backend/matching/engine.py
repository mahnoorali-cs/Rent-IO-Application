"""Does a listing match a requirement? Pure Python, no database: easy to test and to tune.

    evaluate(requirement, property) -> Match | None

Hard rules (no match at all): different type, or an area the person didn't choose.
Soft rules give a partial match with a reason the app can show under the card.
More than MAX_REASONS reasons, or a big miss on rent or size, means no match.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

RENT_TOLERANCE = Decimal("0.15")   # up to 15% over the top of the budget is still a partial match
SIZE_TOLERANCE = Decimal("0.20")   # up to 20% outside the size range
MAX_REASONS = 2
BEDROOMS_PLUS = 4                  # "4+" in the app
BATHROOMS_PLUS = 3                 # "3+"


@dataclass
class Match:
    type: str                                   # "exact" or "partial"
    mismatches: list[dict] = field(default_factory=list)


class NoMatch(Exception):
    pass


def _money(value) -> str:
    return f"PKR {value:,.0f}"


def _rent(req, prop, reasons: list) -> None:
    if req.budget_max is None or prop.monthly_rent <= req.budget_max:
        return  # cheaper than the budget is fine
    over = prop.monthly_rent - req.budget_max
    if over > req.budget_max * RENT_TOLERANCE:
        raise NoMatch
    reasons.append({"field": "monthly_rent", "over_by": float(over), "limit": float(req.budget_max),
                    "label": f"Rent {_money(over)} above your budget"})


def _size(req, prop, reasons: list) -> None:
    if prop.size_sqft is None or (req.size_min_sqft is None and req.size_max_sqft is None):
        return
    low, high = req.size_min_sqft, req.size_max_sqft
    if low is not None and prop.size_sqft < low:
        gap = (low - prop.size_sqft) / low
        word = "smaller"
    elif high is not None and prop.size_sqft > high:
        gap = (prop.size_sqft - high) / high
        word = "bigger"
    else:
        return
    if gap > SIZE_TOLERANCE:
        raise NoMatch
    reasons.append({"field": "size", "percent": round(float(gap) * 100), "direction": word,
                    "label": f"Size about {round(float(gap) * 100)}% {word} than you want"})


def _count(name: str, wanted, listed, plus_from: int, reasons: list) -> None:
    if wanted is None:
        return  # Any
    if listed is None:
        reasons.append({"field": name, "wanted": wanted, "listed": None, "label": f"Number of {name} not listed"})
        return
    ok = listed >= wanted if wanted >= plus_from else listed == wanted
    if ok:
        return
    if abs(listed - wanted) > 1:
        raise NoMatch
    want = f"{wanted}+" if wanted >= plus_from else str(wanted)
    reasons.append({"field": name, "wanted": wanted, "listed": listed, "label": f"{listed} {name}, you want {want}"})


def evaluate(req, prop, area_ids: set[int]) -> Match | None:
    """`area_ids` = the requirement's chosen areas (empty = anywhere)."""
    if req.property_type_id != prop.property_type_id:
        return None
    if area_ids and prop.area_id not in area_ids:
        return None
    reasons: list[dict] = []
    try:
        _rent(req, prop, reasons)
        _size(req, prop, reasons)
        _count("bedrooms", req.bedrooms, prop.bedrooms, BEDROOMS_PLUS, reasons)
        _count("bathrooms", req.bathrooms, prop.bathrooms, BATHROOMS_PLUS, reasons)
    except NoMatch:
        return None
    if req.portions is not None and prop.total_portions != req.portions:
        reasons.append({"field": "portions", "wanted": req.portions, "listed": prop.total_portions,
                        "label": f"{prop.total_portions or '?'} portions, you want {req.portions}"})
    if req.floor_level is not None and prop.floor_level != req.floor_level:
        reasons.append({"field": "floor_level", "wanted": req.floor_level, "listed": prop.floor_level,
                        "label": "Different floor than you want"})
    if len(reasons) > MAX_REASONS:
        return None
    return Match("partial", reasons) if reasons else Match("exact")
