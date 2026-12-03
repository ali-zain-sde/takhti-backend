from django.urls import path

from apps.onboarding.api.views import SchoolProfileView

app_name = "onboarding"

urlpatterns = [
    path("school-profile/", SchoolProfileView.as_view(), name="school-profile"),
]
