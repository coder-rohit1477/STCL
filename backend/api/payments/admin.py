from django.contrib import admin

from payments.models import Payment, Subscription


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "state",
        "period_start",
        "period_end",
        "rides_used",
        "rides_included",
        "amount",
    )
    list_filter = ("state",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("public_id", "student", "amount", "method", "state", "is_sandbox", "paid_at")
    list_filter = ("state", "method", "is_sandbox")
    search_fields = ("public_id", "razorpay_order_id", "razorpay_payment_id")
