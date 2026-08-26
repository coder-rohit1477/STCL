from django.contrib import admin

from engagement.models import Complaint, DeviceToken, Notification, Rating


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "kind", "is_read", "created_at")
    list_filter = ("kind", "is_read")
    search_fields = ("title", "recipient__full_name")


@admin.register(DeviceToken)
class DeviceTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "platform", "is_active", "created_at")
    list_filter = ("platform", "is_active")


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ("ride", "rated_by", "rated_user", "score")
    list_filter = ("score",)


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("subject", "raised_by", "state", "handled_by", "created_at")
    list_filter = ("state",)
    search_fields = ("subject", "description")
