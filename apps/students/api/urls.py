from django.urls import path

from apps.students.api.views import StudentListView

app_name = "students"

urlpatterns = [
    path("students/", StudentListView.as_view(), name="students"),
]
