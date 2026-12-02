from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from apps.accounts.models import User
from apps.audit.services import record_event


@receiver(user_logged_in, dispatch_uid="audit_user_logged_in")
def record_login(sender: object, user: object, **kwargs: object) -> None:
    if isinstance(user, User):
        record_event(action="user.logged_in", actor=user, target=user)


@receiver(user_logged_out, dispatch_uid="audit_user_logged_out")
def record_logout(sender: object, user: object, **kwargs: object) -> None:
    if isinstance(user, User):
        record_event(action="user.logged_out", actor=user, target=user)
