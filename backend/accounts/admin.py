from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import NotificationSettings, OtpCode, User, UserDevice


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    list_display = ["full_name", "phone", "email", "is_staff", "is_active", "created_at"]
    list_filter = ["is_staff", "is_active"]
    search_fields = ["full_name", "phone", "email"]
    readonly_fields = ["public_id", "created_at", "updated_at", "last_login"]
    fieldsets = [
        (None, {"fields": ["public_id", "full_name", "phone", "email", "avatar", "password"]}),
        ("Verification", {"fields": ["phone_verified_at", "email_verified_at"]}),
        ("Access", {"fields": ["is_active", "is_staff", "is_superuser", "groups", "user_permissions"]}),
        ("Dates", {"fields": ["last_login", "deleted_at", "created_at", "updated_at"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"],
                             "fields": ["full_name", "phone", "email", "password1", "password2"]})]


@admin.register(OtpCode)
class OtpCodeAdmin(admin.ModelAdmin):
    list_display = ["destination", "purpose", "channel", "attempts", "expires_at", "consumed_at"]
    list_filter = ["purpose", "channel"]
    exclude = ["code_hash"]


admin.site.register(NotificationSettings)


@admin.register(UserDevice)
class UserDeviceAdmin(admin.ModelAdmin):
    list_display = ["user", "platform", "last_seen_at"]
