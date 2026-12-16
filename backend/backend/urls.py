from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

api_v1 = [
    path("", include("accounts.urls")),
    path("", include("listings.urls")),
    path("", include("billing.urls")),
    path("", include("rentals.urls")),
    path("", include("matching.urls")),
    path("", include("communication.urls")),
]

# API docs. In development anyone on your PC can open them; in production only staff.
docs_guard = (lambda view: view) if settings.DEBUG else staff_member_required

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
    path("api/schema/", docs_guard(SpectacularAPIView.as_view()), name="schema"),
    path("api/docs/", docs_guard(SpectacularSwaggerView.as_view(url_name="schema")), name="swagger-ui"),
]

if settings.DEBUG:  # in production, the web server (nginx) serves uploaded files
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = "Rent IO admin"
admin.site.site_title = "Rent IO admin"
