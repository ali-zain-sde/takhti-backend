from django.urls import path

from apps.students.api.views import (
    StudentAdmissionNumberView,
    StudentDetailView,
    StudentListView,
    StudentWithdrawalView,
)

app_name = "students"

urlpatterns = [
    path("students/", StudentListView.as_view(), name="students"),
    path("students/<uuid:student_id>/", StudentDetailView.as_view(), name="student-detail"),
    path(
        "students/<uuid:student_id>/admission-number/",
        StudentAdmissionNumberView.as_view(),
        name="student-admission-number",
    ),
    path(
        "students/<uuid:student_id>/withdrawal/",
        StudentWithdrawalView.as_view(),
        name="student-withdrawal",
    ),
]
