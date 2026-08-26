from django.contrib import admin

from safety.models import EmergencyContact, SOSAlert, SOSEvent


@admin.register(EmergencyContact)
class EmergencyContactAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "user", "priority")
    search_fields = ("name", "phone", "user__full_name")


class SOSAlertInline(admin.TabularInline):
    model = SOSAlert
    extra = 0


@admin.register(SOSEvent)
class SOSEventAdmin(admin.ModelAdmin):
    list_display = ("public_id", "raised_by", "ride", "state", "created_at")
    list_filter = ("state",)
    inlines = [SOSAlertInline]
    readonly_fields = ("acknowledged_at", "resolved_at")
