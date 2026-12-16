from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.api.urls")),
    path("", include("apps.accounts.api.urls")),
    path("", include("apps.accounts.api.staff_urls")),
    path("", include("apps.academics.api.urls")),
    path("", include("apps.onboarding.api.urls")),
    path("", include("apps.imports.api.urls")),
    path("", include("apps.students.api.urls")),
]
