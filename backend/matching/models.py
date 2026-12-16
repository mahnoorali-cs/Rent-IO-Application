from django.conf import settings
from django.db import models
from django.db.models import F, Q

from common.models import SizeUnit, TimeStampedModel, in_choices, sqft_expression


class RequirementStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    PAUSED = "paused", "Paused"


class Requirement(TimeStampedModel):
    """Saved searches (My requirements). NULL in portions / bedrooms / bathrooms means Any;
    bedrooms 4 means 4+, bathrooms 3 means 3+."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="requirements")
    property_type = models.ForeignKey("listings.PropertyType", on_delete=models.RESTRICT, db_column="property_type",
                                      related_name="+")
    areas = models.ManyToManyField("listings.Area", through="RequirementArea", related_name="requirements")
    size_min = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    size_max = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    size_unit = models.CharField(max_length=5, choices=SizeUnit.choices, default=SizeUnit.MARLA)
    size_min_sqft = models.GeneratedField(expression=sqft_expression("size_min"),
                                          output_field=models.DecimalField(max_digits=12, decimal_places=2),
                                          db_persist=True)
    size_max_sqft = models.GeneratedField(expression=sqft_expression("size_max"),
                                          output_field=models.DecimalField(max_digits=12, decimal_places=2),
                                          db_persist=True)
    portions = models.PositiveSmallIntegerField(null=True, blank=True)
    bedrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    floor_level = models.SmallIntegerField(null=True, blank=True)
    budget_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    budget_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    other_preferences = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=6, choices=RequirementStatus.choices, default=RequirementStatus.ACTIVE)

    class Meta:
        db_table = "requirements"
        indexes = [
            models.Index(fields=["property_type", "budget_min", "budget_max"], name="requirements_match_idx",
                         condition=Q(status="active")),
        ]
        constraints = [
            in_choices("status", RequirementStatus, "requirements_status_chk"),
            in_choices("size_unit", SizeUnit, "requirements_size_unit_chk"),
            models.CheckConstraint(condition=Q(size_min__gt=0) | Q(size_min__isnull=True), name="requirements_size_min_chk"),
            models.CheckConstraint(condition=Q(size_max__gt=0) | Q(size_max__isnull=True), name="requirements_size_max_chk"),
            models.CheckConstraint(condition=Q(size_min__lte=F("size_max")) | Q(size_min__isnull=True) | Q(size_max__isnull=True),
                                   name="requirements_size_range_chk"),
            models.CheckConstraint(condition=Q(budget_min__lte=F("budget_max")) | Q(budget_min__isnull=True) | Q(budget_max__isnull=True),
                                   name="requirements_budget_range_chk"),
            models.CheckConstraint(condition=Q(property_type="house") | Q(portions__isnull=True),
                                   name="requirements_portions_chk"),
            models.CheckConstraint(condition=Q(portions__gte=1, portions__lte=10) | Q(portions__isnull=True),
                                   name="requirements_portions_range_chk"),
        ]


class RequirementArea(models.Model):
    """Locations of a requirement (Johar Town, Wapda Town)."""

    pk = models.CompositePrimaryKey("requirement_id", "area_id")
    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE)
    area = models.ForeignKey("listings.Area", on_delete=models.RESTRICT)

    class Meta:
        db_table = "requirement_areas"


class MatchType(models.TextChoices):
    EXACT = "exact", "Exact match"
    PARTIAL = "partial", "Partial match"


class RequirementMatch(models.Model):
    """Created when a listing is approved; feeds the Home tags and "new match" notifications."""

    pk = models.CompositePrimaryKey("requirement_id", "property_id")
    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE, related_name="matches")
    property = models.ForeignKey("listings.Property", on_delete=models.CASCADE, related_name="requirement_matches")
    match_type = models.CharField(max_length=7, choices=MatchType.choices)
    mismatches = models.JSONField(default=list, blank=True,
                                  help_text='Why partial, e.g. [{"field": "monthly_rent", "over_by": 2000}]')
    notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "requirement_matches"
        verbose_name_plural = "requirement matches"
        constraints = [
            in_choices("match_type", MatchType, "requirement_matches_type_chk"),
            models.CheckConstraint(
                condition=Q(match_type="exact", mismatches=[]) | (Q(match_type="partial") & ~Q(mismatches=[])),
                name="requirement_matches_exact_chk"),
        ]
