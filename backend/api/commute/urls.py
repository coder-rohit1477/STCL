"""Student commute and fee URLs, mounted at /api/v1/.

Every path is a view of the **caller**. None carries an identifier, and none
reads a query parameter — which is what makes another student's commute or fee
statement unreachable rather than merely forbidden.

The more specific /student/fees/current/ is listed before the collection so it
can never be shadowed.
"""

from django.urls import path

from commute.views import (
    StudentCommuteView,
    StudentCurrentFeeView,
    StudentFeeListView,
)

urlpatterns = [
    path("student/commute/", StudentCommuteView.as_view(), name="student-commute"),
    path("student/fees/current/", StudentCurrentFeeView.as_view(), name="student-fee-current"),
    path("student/fees/", StudentFeeListView.as_view(), name="student-fees"),
]
