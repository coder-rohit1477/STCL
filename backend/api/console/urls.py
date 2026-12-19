"""Admin panel URLs, mounted at /api/v1/admin/.

`/admin/sos/` is deliberately absent: the emergency queue already exists in
`safety.urls` and Phase 3 clients depend on it. This module adds to the admin
surface rather than moving any part of it.
"""

from django.urls import path

from console.views import (
    AdminComplaintListView,
    AdminComplaintStateView,
    AdminDriverApproveView,
    AdminDriverDetailView,
    AdminDriverListView,
    AdminDriverRejectView,
    AdminFeePaymentListView,
    AdminLoginView,
    AdminPaymentListView,
    AdminRideDetailView,
    AdminRideListView,
    AdminStudentListView,
    DashboardView,
)

urlpatterns = [
    # Sign-in — the only path here that does not require an admin token.
    path("admin/login/", AdminLoginView.as_view(), name="admin-login"),
    path("admin/dashboard/", DashboardView.as_view(), name="admin-dashboard"),
    # Driver verification. The action paths come before the <uuid:> detail.
    path("admin/drivers/", AdminDriverListView.as_view(), name="admin-drivers"),
    path(
        "admin/drivers/<uuid:public_id>/approve/",
        AdminDriverApproveView.as_view(),
        name="admin-driver-approve",
    ),
    path(
        "admin/drivers/<uuid:public_id>/reject/",
        AdminDriverRejectView.as_view(),
        name="admin-driver-reject",
    ),
    path(
        "admin/drivers/<uuid:public_id>/",
        AdminDriverDetailView.as_view(),
        name="admin-driver-detail",
    ),
    # Registers and monitoring
    path("admin/students/", AdminStudentListView.as_view(), name="admin-students"),
    path("admin/rides/", AdminRideListView.as_view(), name="admin-rides"),
    path(
        "admin/rides/<uuid:public_id>/",
        AdminRideDetailView.as_view(),
        name="admin-ride-detail",
    ),
    # Complaints
    path("admin/complaints/", AdminComplaintListView.as_view(), name="admin-complaints"),
    path(
        "admin/complaints/<uuid:public_id>/state/",
        AdminComplaintStateView.as_view(),
        name="admin-complaint-state",
    ),
    # Payments — read-only. There is no admin write path to a payment.
    path("admin/payments/", AdminPaymentListView.as_view(), name="admin-payments"),
    path("admin/fee-payments/", AdminFeePaymentListView.as_view(), name="admin-fee-payments"),
]
