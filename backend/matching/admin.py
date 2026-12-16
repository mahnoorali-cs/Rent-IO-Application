# Favourites and requirement matches use composite primary keys, which the Django admin
# cannot show yet. Query them in the shell or the API instead.
from django.contrib import admin

from .models import Requirement


@admin.register(Requirement)
class RequirementAdmin(admin.ModelAdmin):
    list_display = ["user", "property_type", "budget_min", "budget_max", "status", "created_at"]
    list_filter = ["status", "property_type"]

