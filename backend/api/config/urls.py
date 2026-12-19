"""Root URL configuration for the STCL backend."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/v1/", include("core.urls")),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/", include("rides.urls")),
    path("api/v1/", include("accounts.guardian_urls")),
    path("api/v1/", include("accounts.driver_urls")),
    path("api/v1/", include("accounts.student_urls")),
    path("api/v1/", include("commute.urls")),
    path("api/v1/", include("commute.driver_urls")),
    path("api/v1/", include("fleet.urls")),
    path("api/v1/", include("safety.urls")),
    path("api/v1/", include("engagement.urls")),
    path("api/v1/", include("payments.urls")),
    # The admin panel's own surface. Mounted after safety.urls, which already
    # owns /admin/sos/ — Phase 3 clients depend on that path, so Phase 5 adds
    # around it rather than moving it.
    path("api/v1/", include("console.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]

# A JSON 500 carrying the request id, in place of Django's HTML error page.
handler500 = "core.exceptions.server_error"

# Uploaded driver documents are served by Django in development only, so an
# admin reviewing a licence can actually open it. A real deployment puts these
# behind a storage backend with its own access control.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
