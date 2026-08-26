from django.urls import path

from core.views import DomainContractView, HealthView

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("domain/", DomainContractView.as_view(), name="domain-contract"),
]
