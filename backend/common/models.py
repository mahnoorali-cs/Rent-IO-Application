"""Shared building blocks for every Rent IO app.

`common` is a plain Python package, not a Django app: it holds abstract models and
helpers only, so it never gets tables or migrations of its own.
"""
from django.db import models
from django.db.models import Case, F, Q, Value, When


class TimeStampedModel(models.Model):
    """Adds created_at / updated_at to a model."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SizeUnit(models.TextChoices):
    MARLA = "marla", "Marla"
    KANAL = "kanal", "Kanal"
    SQFT = "sqft", "Sq ft"
    SQYD = "sqyd", "Sq yd"
    SQM = "sqm", "Sq m"


# 1 marla = 225 sq ft (modern Lahore societies), 1 kanal = 20 marla.
SQFT_PER_UNIT = {"marla": 225, "kanal": 4500, "sqyd": 9, "sqm": 10.7639, "sqft": 1}


def sqft_expression(value_field: str, unit_field: str = "size_unit"):
    """Database expression that converts a size to square feet (for GeneratedField)."""
    return F(value_field) * Case(
        *[When(**{unit_field: unit}, then=Value(factor)) for unit, factor in SQFT_PER_UNIT.items()],
        default=Value(1),
        output_field=models.DecimalField(max_digits=10, decimal_places=4),
    )


def in_choices(field: str, choices, name: str, allow_null: bool = False) -> models.CheckConstraint:
    """CheckConstraint that only allows the values of a TextChoices class."""
    q = Q(**{f"{field}__in": choices.values})
    if allow_null:
        q |= Q(**{f"{field}__isnull": True})
    return models.CheckConstraint(condition=q, name=name)
