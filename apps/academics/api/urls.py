from django.urls import path

from apps.academics.api.class_views import (
    ClassDetailView,
    ClassListView,
    ClassPresetView,
    ClassSectionListView,
    ClassStructureView,
    SectionDetailView,
)
from apps.academics.api.views import AcademicSessionActivateView, AcademicSessionListView

app_name = "academics"

urlpatterns = [
    path("academic-sessions/", AcademicSessionListView.as_view(), name="sessions"),
    path(
        "academic-sessions/<uuid:session_id>/activate/",
        AcademicSessionActivateView.as_view(),
        name="session-activate",
    ),
    path("class-structure/", ClassStructureView.as_view(), name="class-structure"),
    path("class-structure/presets/", ClassPresetView.as_view(), name="class-presets"),
    path("classes/", ClassListView.as_view(), name="classes"),
    path("classes/<uuid:class_id>/", ClassDetailView.as_view(), name="class-detail"),
    path(
        "classes/<uuid:class_id>/sections/",
        ClassSectionListView.as_view(),
        name="class-sections",
    ),
    path("sections/<uuid:section_id>/", SectionDetailView.as_view(), name="section-detail"),
]
