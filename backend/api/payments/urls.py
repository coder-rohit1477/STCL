"""Payment and subscription URLs."""

from django.urls import path

from payments.views import (
    ActiveSubscriptionView,
    PaymentDemoCompleteView,
    PaymentDetailView,
    PaymentFailView,
    PaymentListView,
    PaymentVerifyView,
    RidePaymentStartView,
    RideSubscriptionSettleView,
    SubscriptionDetailView,
    SubscriptionListCreateView,
    SubscriptionQuoteView,
)

urlpatterns = [
    # Paying for a ride
    path(
        "rides/<uuid:public_id>/pay/",
        RidePaymentStartView.as_view(),
        name="ride-pay",
    ),
    path(
        "rides/<uuid:public_id>/pay/subscription/",
        RideSubscriptionSettleView.as_view(),
        name="ride-pay-subscription",
    ),
    # Payments
    path("payments/", PaymentListView.as_view(), name="payment-list"),
    path(
        "payments/<uuid:public_id>/",
        PaymentDetailView.as_view(),
        name="payment-detail",
    ),
    path(
        "payments/<uuid:public_id>/verify/",
        PaymentVerifyView.as_view(),
        name="payment-verify",
    ),
    path(
        "payments/<uuid:public_id>/fail/",
        PaymentFailView.as_view(),
        name="payment-fail",
    ),
    path(
        "payments/<uuid:public_id>/demo-complete/",
        PaymentDemoCompleteView.as_view(),
        name="payment-demo-complete",
    ),
    # Subscriptions — the specific paths come before the <uuid:> catch-all.
    path(
        "subscriptions/",
        SubscriptionListCreateView.as_view(),
        name="subscription-list-create",
    ),
    path(
        "subscriptions/quote/",
        SubscriptionQuoteView.as_view(),
        name="subscription-quote",
    ),
    path(
        "subscriptions/active/",
        ActiveSubscriptionView.as_view(),
        name="subscription-active",
    ),
    path(
        "subscriptions/<uuid:public_id>/",
        SubscriptionDetailView.as_view(),
        name="subscription-detail",
    ),
]
