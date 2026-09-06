"""Student identity URLs, mounted at /api/v1/ alongside the other role paths.

Sits next to `driver_urls.py` for the same reason that module exists: a
student's own profile is not an authentication concern, so it belongs with the
ride and commute paths rather than under /auth/.

Every path here is a view of the **caller**. None takes an identifier.
"""

from django.urls import path

from accounts.views import StudentProfileView

urlpatterns = [
    path("student/profile/", StudentProfileView.as_view(), name="student-profile"),
]
