from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.invites import InviteStatus, invite_status
from apps.accounts.models import Membership, Role, StaffInvite, User
from apps.accounts.selectors import InvitationPreview
from apps.core.phone import normalize_pakistani_mobile
from apps.tenancy.models import Campus


class StaffCampusSerializer(serializers.ModelSerializer[Campus]):
    class Meta:
        model = Campus
        fields = ("id", "name")
        read_only_fields = fields


class StaffUserSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ("id", "full_name", "phone")
        read_only_fields = fields


class StaffMemberSerializer(serializers.ModelSerializer[Membership]):
    user = StaffUserSerializer(read_only=True)
    campus = StaffCampusSerializer(read_only=True, allow_null=True)
    joined_at = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Membership
        fields = ("id", "role", "user", "campus", "joined_at")
        read_only_fields = fields


class StaffInviteSerializer(serializers.ModelSerializer[StaffInvite]):
    campus = StaffCampusSerializer(read_only=True, allow_null=True)
    invited_by = serializers.CharField(source="invited_by.full_name", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = StaffInvite
        fields = (
            "id",
            "full_name",
            "phone",
            "role",
            "campus",
            "status",
            "invited_by",
            "expires_at",
            "created_at",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=InviteStatus.choices))
    def get_status(self, invite: StaffInvite) -> str:
        return invite_status(invite, now=timezone.now())


class StaffDirectorySerializer(serializers.Serializer[dict[str, object]]):
    members = StaffMemberSerializer(many=True, read_only=True)
    invites = StaffInviteSerializer(many=True, read_only=True)


class IssuedInviteSerializer(serializers.Serializer[dict[str, object]]):
    invite = StaffInviteSerializer(read_only=True)
    invite_url = serializers.URLField(read_only=True)


class StaffInviteInputSerializer(serializers.Serializer[dict[str, object]]):
    phone = serializers.CharField(max_length=32)
    full_name = serializers.CharField(max_length=150)
    role = serializers.ChoiceField(choices=Role.choices)
    campus_id = serializers.UUIDField(required=False, allow_null=True, default=None)

    def validate_phone(self, value: str) -> str:
        return normalize_pakistani_mobile(value)


class MemberRoleSerializer(serializers.Serializer[dict[str, str]]):
    role = serializers.ChoiceField(choices=Role.choices)


class InvitationTokenSerializer(serializers.Serializer[dict[str, str]]):
    token = serializers.CharField(max_length=128)


class InvitationAcceptanceSerializer(InvitationTokenSerializer):
    password = serializers.CharField(
        max_length=128,
        trim_whitespace=False,
        write_only=True,
        style={"input_type": "password"},
    )


class InvitationPreviewSerializer(serializers.Serializer[InvitationPreview]):
    organisation = serializers.CharField(read_only=True)
    campus = serializers.CharField(read_only=True, allow_null=True)
    full_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    role = serializers.ChoiceField(choices=Role.choices, read_only=True)
    status = serializers.ChoiceField(choices=InviteStatus.choices, read_only=True)
    has_account = serializers.BooleanField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
