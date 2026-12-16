from django.contrib import admin, messages

from . import services
from .models import Area, City, Property, PropertyStatus, PropertyMedia, PropertyReview, PropertyType, Report, Society


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active"]
    search_fields = ["name"]


@admin.register(Area)
class AreaAdmin(admin.ModelAdmin):
    list_display = ["name", "city"]
    list_filter = ["city"]
    search_fields = ["name"]


@admin.register(Society)
class SocietyAdmin(admin.ModelAdmin):
    list_display = ["name", "area"]
    search_fields = ["name", "area__name"]


@admin.register(PropertyType)
class PropertyTypeAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "category", "sort_order", "is_active"]


class PropertyMediaInline(admin.TabularInline):
    model = PropertyMedia
    extra = 0


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ["__str__", "owner", "status", "monthly_rent", "submitted_at", "approved_at"]
    list_filter = ["status", "property_type", "area__city"]
    search_fields = ["public_id", "owner__full_name", "owner__phone", "area__name", "address_line"]
    readonly_fields = ["public_id", "size_sqft", "boosted_until", "approved_at", "created_at", "updated_at"]
    autocomplete_fields = ["owner", "area", "society"]
    inlines = [PropertyMediaInline]
    actions = ["approve_selected"]

    @admin.action(description="Approve selected listings (waiting for review)")
    def approve_selected(self, request, queryset):
        pending = queryset.filter(status=PropertyStatus.PENDING_REVIEW)
        for prop in pending:
            services.approve_listing(prop, request.user)
        skipped = queryset.count() - len(pending)
        self.message_user(request, f"Approved {len(pending)} listing(s)."
                          + (f" Skipped {skipped} not waiting for review." if skipped else ""))

    def save_model(self, request, obj, form, change):
        """Approve or reject from the edit page: set Status (and Rejection reason) and save."""
        before = Property.objects.filter(pk=obj.pk).values_list("status", flat=True).first() if change else None
        if change and obj.status != before and obj.status in (PropertyStatus.APPROVED, PropertyStatus.REJECTED):
            if obj.status == PropertyStatus.REJECTED and not obj.rejection_reason:
                obj.status = before
                super().save_model(request, obj, form, change)
                self.message_user(request, "Write a rejection reason to reject a listing.", level=messages.ERROR)
                return
            target, reason = obj.status, obj.rejection_reason
            obj.status = before
            obj.rejection_reason = obj.rejection_reason if before == PropertyStatus.REJECTED else None
            super().save_model(request, obj, form, change)  # save other edits first
            if target == PropertyStatus.APPROVED:
                services.approve_listing(obj, request.user)
            else:
                services.reject_listing(obj, request.user, reason)
            return
        super().save_model(request, obj, form, change)


@admin.register(PropertyReview)
class PropertyReviewAdmin(admin.ModelAdmin):
    list_display = ["property", "decision", "reviewer", "created_at"]
    list_filter = ["decision"]


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["reason", "reporter", "property", "reported_user", "status", "created_at"]
    list_filter = ["status", "reason"]
