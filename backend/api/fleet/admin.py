from django.contrib import admin

from fleet.models import Vehicle


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        "registration_number",
        "driver",
        "make",
        "model",
        "verification_state",
        "is_active",
    )
    list_filter = ("verification_state", "is_active")
    search_fields = ("registration_number", "driver__licence_number")
