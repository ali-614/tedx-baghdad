"""Business actions for members (kept out of views so they are easy to test)."""

import logging
import secrets

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext as _

from .models import User

logger = logging.getLogger(__name__)


def set_password_link(user: User) -> str:
    """Absolute one-time link where the member chooses their password."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
    return f"{settings.SITE_URL}{path}"


def create_member(form, invited_by: User) -> User:
    """
    Save a new member and email them a link to choose their password.

    The account gets a long random password nobody knows, so the normal
    "forgot password" page also works if the invitation email is lost.
    """
    user = form.save(commit=False)
    user.language = translation.get_language() or "en"  # invite in the inviter's language
    user.set_password(secrets.token_urlsafe(32))
    user.save()
    transaction.on_commit(lambda: send_invitation(user, invited_by))
    return user


def send_invitation(user: User, invited_by: User) -> None:
    context = {"user": user, "invited_by": invited_by, "link": set_password_link(user)}
    try:
        with translation.override(user.language):
            send_mail(
                subject=_("You're invited to the TEDx Baghdad task tracker"),
                message=render_to_string("accounts/email/invitation.txt", context),
                from_email=None,
                recipient_list=[user.email],
            )
    except Exception:  # never break the request because SMTP is down
        logger.exception("Could not send invitation email to user %s", user.pk)


def replace_avatar(old_name: str, user: User) -> None:
    """Delete the previous photo file once the new one is saved."""
    if old_name and old_name != user.avatar.name:
        storage = user.avatar.storage
        transaction.on_commit(lambda: storage.delete(old_name))
