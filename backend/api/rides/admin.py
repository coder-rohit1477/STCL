from django.contrib import admin

from rides.models import Geofence, Ride, RideLocationPing


@admin.register(Ride)
class RideAdmin(admin.ModelAdmin):
    list_display = (
        "public_id",
        "student",
        "driver",
        "ride_type",
        "state",
        "fare_amount",
        "created_at",
    )
    list_filter = ("state", "ride_type")
    search_fields = ("public_id", "student__university_id", "pickup_address", "dropoff_address")
    readonly_fields = ("accepted_at", "started_at", "completed_at", "cancelled_at")


@admin.register(RideLocationPing)
class RideLocationPingAdmin(admin.ModelAdmin):
    list_display = ("ride", "latitude", "longitude", "recorded_at", "is_simulated")
    list_filter = ("is_simulated",)


@admin.register(Geofence)
class GeofenceAdmin(admin.ModelAdmin):
    list_display = ("name", "centre_latitude", "centre_longitude", "radius_metres", "is_active")
    list_filter = ("is_active",)
