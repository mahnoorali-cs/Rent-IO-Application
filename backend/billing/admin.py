from django.contrib import admin

from .models import Payment, PricingPlan, PropertyBoost


@admin.register(PricingPlan)
class PricingPlanAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "code", "price", "duration_days", "is_active"]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["public_id", "user", "property", "plan_kind", "amount", "method", "status", "paid_at"]
    list_filter = ["status", "plan_kind", "method"]
    readonly_fields = ["public_id", "gateway_response", "created_at", "updated_at"]


@admin.register(PropertyBoost)
class PropertyBoostAdmin(admin.ModelAdmin):
    list_display = ["property", "starts_at", "ends_at"]
