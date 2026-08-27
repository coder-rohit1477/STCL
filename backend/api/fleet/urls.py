"""Vehicle URLs. Driver-facing only — admin review lives under /admin/drivers/."""

from django.urls import path

from fleet.views import DriverVehicleView

urlpatterns = [
    path("driver/vehicle/", DriverVehicleView.as_view(), name="driver-vehicle"),
]
