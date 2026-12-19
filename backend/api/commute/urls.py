"""Student commute and fee URLs, mounted at /api/v1/.

The read endpoints are views of the **caller**: none carries an identifier, and
none reads a query parameter, which makes another student's commute or fee
statement unreachable rather than merely forbidden.

Paying needs to name a statement or a payment, so those paths take an id. Each
is resolved inside the caller's own rows (see `commute.payment_views`), so an id
belonging to someone else answers 404 exactly like one that does not exist.

The more specific /student/fees/current/ is listed before the collection so it
can never be shadowed.
"""

from django.urls import path

from commute.payment_views import (
    StudentFeePaymentDemoCompleteView,
    StudentFeePaymentFailView,
    StudentFeePaymentVerifyView,
    StudentFeePayView,
)
from commute.views import (
    StudentCommuteView,
    StudentCurrentFeeView,
    StudentFeeListView,
)

urlpatterns = [
    path("student/commute/", StudentCommuteView.as_view(), name="student-commute"),
    path("student/fees/current/", StudentCurrentFeeView.as_view(), name="student-fee-current"),
    path("student/fees/", StudentFeeListView.as_view(), name="student-fees"),
    path(
        "student/fees/<uuid:public_id>/pay/",
        StudentFeePayView.as_view(),
        name="student-fee-pay",
    ),
    path(
        "student/fee-payments/<uuid:public_id>/verify/",
        StudentFeePaymentVerifyView.as_view(),
        name="student-fee-payment-verify",
    ),
    path(
        "student/fee-payments/<uuid:public_id>/fail/",
        StudentFeePaymentFailView.as_view(),
        name="student-fee-payment-fail",
    ),
    path(
        "student/fee-payments/<uuid:public_id>/demo-complete/",
        StudentFeePaymentDemoCompleteView.as_view(),
        name="student-fee-payment-demo-complete",
    ),
]
