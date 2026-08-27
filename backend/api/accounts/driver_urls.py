"""Driver identity URLs, mounted at /api/v1/ alongside the other /driver/ paths.

Verification is not an authentication concern, so these sit next to the ride and
vehicle paths rather than under /auth/.
"""

from django.urls import path

from accounts.views import DriverDocumentSubmitView, DriverProfileView

urlpatterns = [
    path("driver/profile/", DriverProfileView.as_view(), name="driver-profile"),
    path(
        "driver/documents/",
        DriverDocumentSubmitView.as_view(),
        name="driver-documents",
    ),
]
