from django.urls import path

from apps.accounts.api.staff_views import (
    InvitationAcceptanceView,
    InvitationPreviewView,
    StaffDirectoryView,
    StaffInviteDetailView,
    StaffInviteLinkView,
    StaffInviteListView,
    StaffMemberDetailView,
)

app_name = "staff"

urlpatterns = [
    path("staff/", StaffDirectoryView.as_view(), name="directory"),
    path("staff/invites/", StaffInviteListView.as_view(), name="invites"),
    path("staff/invites/<uuid:invite_id>/", StaffInviteDetailView.as_view(), name="invite-detail"),
    path(
        "staff/invites/<uuid:invite_id>/link/",
        StaffInviteLinkView.as_view(),
        name="invite-link",
    ),
    path(
        "staff/members/<uuid:membership_id>/",
        StaffMemberDetailView.as_view(),
        name="member-detail",
    ),
    path("invitations/preview/", InvitationPreviewView.as_view(), name="invitation-preview"),
    path(
        "invitations/acceptance/",
        InvitationAcceptanceView.as_view(),
        name="invitation-acceptance",
    ),
]
