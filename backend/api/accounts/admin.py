from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from accounts.models import DriverProfile, Guardian, StudentProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("phone", "full_name", "role", "is_phone_verified", "is_active")
    list_filter = ("role", "is_phone_verified", "is_active", "is_staff")
    search_fields = ("phone", "full_name", "email")
    ordering = ("-created_at",)
    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        ("Profile", {"fields": ("full_name", "email", "role", "is_phone_verified")}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone", "full_name", "role", "password1", "password2"),
            },
        ),
    )


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("university_id", "user", "verification_state", "college_name")
    list_filter = ("verification_state",)
    search_fields = ("university_id", "user__full_name", "user__phone")


@admin.register(DriverProfile)
class DriverProfileAdmin(admin.ModelAdmin):
    list_display = ("licence_number", "user", "verification_state", "is_online", "average_rating")
    list_filter = ("verification_state", "is_online")
    search_fields = ("licence_number", "user__full_name", "user__phone")
    readonly_fields = ("verified_at",)


@admin.register(Guardian)
class GuardianAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "student",
        "relationship",
        "can_view_live_location",
        "receives_sos_alerts",
    )
    list_filter = ("can_view_live_location", "receives_sos_alerts")
    search_fields = ("user__full_name", "student__university_id")
