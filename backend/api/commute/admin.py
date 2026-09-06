from django.contrib import admin

from commute.models import (
    CabAssignment,
    ClusteringRun,
    CollegeHoliday,
    FeePayment,
    MonthlyFeeStatement,
    PickupCluster,
    StudentAbsence,
    StudentAssignment,
)


@admin.register(PickupCluster)
class PickupClusterAdmin(admin.ModelAdmin):
    list_display = ("name", "diameter_km", "radius_km", "is_active", "computed_at")
    list_filter = ("is_active", "algorithm_version")
    search_fields = ("name",)


@admin.register(CabAssignment)
class CabAssignmentAdmin(admin.ModelAdmin):
    list_display = ("label", "vehicle", "driver", "cluster", "is_active", "effective_from")
    list_filter = ("is_active",)
    search_fields = ("label", "vehicle__registration_number", "cluster__name")


@admin.register(StudentAssignment)
class StudentAssignmentAdmin(admin.ModelAdmin):
    list_display = ("student", "cab_assignment", "pickup_sequence", "is_active")
    list_filter = ("is_active",)
    search_fields = ("student__university_id",)


@admin.register(CollegeHoliday)
class CollegeHolidayAdmin(admin.ModelAdmin):
    list_display = ("name", "start_date", "end_date", "college_name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "college_name")


@admin.register(StudentAbsence)
class StudentAbsenceAdmin(admin.ModelAdmin):
    list_display = ("student", "start_date", "end_date", "reason")
    search_fields = ("student__university_id", "reason")


@admin.register(MonthlyFeeStatement)
class MonthlyFeeStatementAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "period_year",
        "period_month",
        "base_fee",
        "reduction_rate",
        "payable_amount",
    )
    list_filter = ("period_year", "period_month", "reduction_reason")
    search_fields = ("student__university_id",)


@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    list_display = ("statement", "amount", "method", "state", "paid_at")
    list_filter = ("state", "method", "is_sandbox")


@admin.register(ClusteringRun)
class ClusteringRunAdmin(admin.ModelAdmin):
    list_display = (
        "computed_at",
        "changed",
        "clusters_created",
        "students_assigned",
        "students_unassigned",
        "algorithm_version",
    )
    list_filter = ("changed", "algorithm_version")
    readonly_fields = ("result_fingerprint",)
