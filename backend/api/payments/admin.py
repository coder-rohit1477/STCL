from django.contrib import admin

from payments.models import Payment, Subscription


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    """Monthly plans. Admin-readable so reporting can be built later."""

    list_display = (
        "public_id",
        "student",
        "state",
        "pickup_address",
        "dropoff_address",
        "schedule_summary",
        "period_start",
        "period_end",
        "amount",
        "rides_used",
    )
    list_filter = ("state",)
    search_fields = (
        "public_id",
        "student__university_id",
        "pickup_address",
        "dropoff_address",
    )
    readonly_fields = ("activated_at", "cancelled_at")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Payments. Gateway ids are readable; no card data is ever stored."""

    list_display = (
        "reference",
        "student",
        "amount",
        "settles",
        "method",
        "state",
        "provider",
        "is_sandbox",
        "paid_at",
    )
    list_filter = ("state", "method", "provider", "is_sandbox")
    search_fields = (
        "public_id",
        "razorpay_order_id",
        "razorpay_payment_id",
        "student__university_id",
    )
    readonly_fields = (
        "razorpay_order_id",
        "razorpay_payment_id",
        "razorpay_signature",
        "verified_at",
        "paid_at",
        "refunded_at",
    )
