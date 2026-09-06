"""Driver commute URLs, mounted at /api/v1/.

Sits alongside `accounts.driver_urls` (which owns /driver/profile/ and
/driver/documents/) and the /driver/ ride paths in `rides.urls`. The four paths
here collide with none of them.

Every path is a view of the **caller**. None carries an identifier, and none
reads a query parameter — which is what makes another driver's cab, roster or
standing unreachable rather than merely forbidden.
"""

from django.urls import path

from commute.driver_views import (
    DriverDashboardView,
    DriverPerformanceView,
    DriverRosterView,
    DriverRouteView,
)

urlpatterns = [
    path("driver/dashboard/", DriverDashboardView.as_view(), name="driver-dashboard"),
    path("driver/roster/", DriverRosterView.as_view(), name="driver-roster"),
    path("driver/route/", DriverRouteView.as_view(), name="driver-route"),
    path("driver/performance/", DriverPerformanceView.as_view(), name="driver-performance"),
]
