from django.urls import path

from apps.academics.api.views import AcademicSessionActivateView, AcademicSessionListView

app_name = "academics"

urlpatterns = [
    path("academic-sessions/", AcademicSessionListView.as_view(), name="sessions"),
    path(
        "academic-sessions/<uuid:session_id>/activate/",
        AcademicSessionActivateView.as_view(),
        name="session-activate",
    ),
]
