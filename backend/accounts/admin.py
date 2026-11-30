"""Django Admin registration for Account, LoginIdentity, and AccountPreference."""

from django.contrib import admin

from accounts.models import Account, AccountPreference, LoginIdentity


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = (
        "account_id",
        "display_name",
        "status",
        "is_active",
        "is_staff",
        "created_at",
    )
    list_filter = ("status", "is_active", "is_staff")
    search_fields = ("account_id", "display_name")
    readonly_fields = ("account_id", "created_at", "updated_at", "deleted_at")


@admin.register(LoginIdentity)
class LoginIdentityAdmin(admin.ModelAdmin):
    list_display = ("id", "account", "provider", "identifier", "verified_at", "created_at")
    list_filter = ("provider",)
    search_fields = ("identifier", "account__account_id")
    readonly_fields = ("created_at",)


@admin.register(AccountPreference)
class AccountPreferenceAdmin(admin.ModelAdmin):
    list_display = ("account", "updated_at")
    search_fields = ("account__account_id",)
    readonly_fields = ("updated_at",)
