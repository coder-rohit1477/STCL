"""Guardian URLs, mounted at /api/v1/ rather than under /auth/.

Managing guardians is not an authentication concern, so these sit alongside the
ride and SOS paths: student-facing ones under /guardians/, the guardian's own
read-side under /guardian/.
"""

from django.urls import path

from accounts.views import (
    GuardianStudentListView,
    StudentGuardianDetailView,
    StudentGuardianListCreateView,
)

urlpatterns = [
    # Student manages who may follow them.
    path(
        "guardians/",
        StudentGuardianListCreateView.as_view(),
        name="student-guardians",
    ),
    path(
        "guardians/<uuid:public_id>/",
        StudentGuardianDetailView.as_view(),
        name="student-guardian-detail",
    ),
    # Guardian's own view.
    path(
        "guardian/students/",
        GuardianStudentListView.as_view(),
        name="guardian-students",
    ),
]
