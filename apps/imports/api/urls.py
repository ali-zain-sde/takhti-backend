from django.urls import path

from apps.imports.api.views import (
    ImportBatchView,
    ImportCommitView,
    ImportErrorReportView,
    ImportProgressView,
    ImportValidationView,
    StudentImportUploadView,
)

app_name = "imports"

urlpatterns = [
    path("imports/students/", StudentImportUploadView.as_view(), name="student-upload"),
    path("imports/<uuid:batch_id>/", ImportBatchView.as_view(), name="batch"),
    path(
        "imports/<uuid:batch_id>/validation/",
        ImportValidationView.as_view(),
        name="validation",
    ),
    path("imports/<uuid:batch_id>/commit/", ImportCommitView.as_view(), name="commit"),
    path("imports/<uuid:batch_id>/progress/", ImportProgressView.as_view(), name="progress"),
    path("imports/<uuid:batch_id>/errors.csv", ImportErrorReportView.as_view(), name="errors"),
]
