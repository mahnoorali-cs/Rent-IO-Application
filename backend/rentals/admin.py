from django.contrib import admin

from .models import RentInstallment, RentPayment, Tenancy, VisitRequest


@admin.register(VisitRequest)
class VisitRequestAdmin(admin.ModelAdmin):
    list_display = ["property", "requester", "preferred_date", "preferred_slot", "status", "scheduled_at"]
    list_filter = ["status"]


class RentInstallmentInline(admin.TabularInline):
    model = RentInstallment
    extra = 0
    readonly_fields = ["status", "paid_at"]


@admin.register(Tenancy)
class TenancyAdmin(admin.ModelAdmin):
    list_display = ["property", "landlord", "tenant", "monthly_rent", "start_month", "end_month", "status"]
    list_filter = ["status"]
    inlines = [RentInstallmentInline]


@admin.register(RentPayment)
class RentPaymentAdmin(admin.ModelAdmin):
    list_display = ["installment", "submitted_by", "method", "amount", "paid_on", "status"]
    list_filter = ["status", "method"]
