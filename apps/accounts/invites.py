import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.db import connection, models
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import StaffInvite

INVITE_LIFETIME = timedelta(days=7)


class InviteStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    EXPIRED = "expired", _("Expired")
    ACCEPTED = "accepted", _("Accepted")
    REVOKED = "revoked", _("Revoked")


def new_invite_token() -> str:
    return secrets.token_urlsafe(32)


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite_url(token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/invite#{token}"


def invite_status(invite: StaffInvite, *, now: datetime) -> InviteStatus:
    if invite.accepted_at is not None:
        return InviteStatus.ACCEPTED
    if invite.revoked_at is not None:
        return InviteStatus.REVOKED
    if invite.expires_at <= now:
        return InviteStatus.EXPIRED
    return InviteStatus.PENDING


def invite_organisation_id(token: str) -> UUID | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT app_staff_invite_organisation(%s)", [hash_invite_token(token)])
        row = cursor.fetchone()
    return row[0] if row else None
