"""
Self sign-up ("Create an account" on the login page).

How it works, and why it is safe:
  1. Anyone can fill in the form and pick a team.
  2. The account is created INACTIVE (signup_pending=True). It cannot log in
     and does not appear in the member directory.
  3. The team's leaders and the organizers get a notification and approve or
     reject it on the "Sign-up requests" page.
  4. Approval activates the account; rejection deletes it. The person gets an email.

The form never reveals whether an email is already registered: the same
"request sent" page is shown, and the real owner of the address gets an
email instead. Requests are limited per IP address (SIGNUP_MAX_PER_HOUR).
"""

import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.text import format_lazy
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Role, User

logger = logging.getLogger(__name__)


# --- Rate limiting --------------------------------------------------------------


def _rate_key(request) -> str:
    ip = request.META.get("REMOTE_ADDR", "")
    return "signup-rate:" + hashlib.sha256(ip.encode()).hexdigest()


def is_rate_limited(request) -> bool:
    return cache.get(_rate_key(request), 0) >= settings.SIGNUP_MAX_PER_HOUR


def count_attempt(request) -> None:
    key = _rate_key(request)
    cache.add(key, 0, timeout=60 * 60)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=60 * 60)


# --- Who reviews which request -------------------------------------------------


def reviewable_signups(user: User):
    """Pending sign-ups this user may approve or reject."""
    pending = User.objects.filter(signup_pending=True, is_active=False).select_related("team")
    if user.is_organizer:
        return pending
    if user.is_leader:
        return pending.filter(team_id=user.team_id)
    return User.objects.none()


def _reviewers_for(team_id):
    return User.objects.filter(is_active=True).filter(
        Q(role=Role.ORGANIZER) | Q(is_superuser=True) | Q(role=Role.LEADER, team_id=team_id)
    )


# --- Actions --------------------------------------------------------------------


def request_account(data: dict) -> User | None:
    """
    Create a pending account from the sign-up form's cleaned data.
    Returns None (and quietly emails the owner) if the email is already registered.
    """
    email = data["email"]
    if User.objects.filter(email__iexact=email).exists():
        transaction.on_commit(lambda: _email(email, "accounts/email/signup_exists.txt", {}))
        return None

    user = User(
        email=email,
        full_name=data["full_name"],
        phone=data.get("phone", ""),
        team=data["team"],
        role=Role.VOLUNTEER,
        is_active=False,
        signup_pending=True,
        language=translation.get_language() or "en",
    )
    if data.get("avatar"):
        user.avatar = data["avatar"]  # already re-encoded by the form; stored under a random name
    user.set_password(data["password1"])
    user.save()

    notify(
        _reviewers_for(user.team_id),
        Notification.Kind.SIGNUP,
        format_lazy(
            gettext_lazy("{name} asked to join {team}. Approve or reject the request."),
            name=user.full_name,
            team=user.team.name,
        ),
    )
    return user


def approve(member: User) -> None:
    member.is_active = True
    member.save(update_fields=["is_active"])
    context = {"user": member, "link": settings.SITE_URL + reverse("accounts:login")}
    transaction.on_commit(lambda: _email(member.email, "accounts/email/signup_approved.txt", context, member))


def reject(member: User) -> None:
    email, language = member.email, member.language
    context = {"name": member.full_name}
    if member.avatar:
        member.avatar.delete(save=False)
    member.delete()  # a pending account never logged in and owns no data
    transaction.on_commit(
        lambda: _email(email, "accounts/email/signup_rejected.txt", context, language=language)
    )


def _email(address: str, template: str, context: dict, user: User | None = None, language=None) -> None:
    language = language or (user.language if user else None) or translation.get_language() or "en"
    try:
        with translation.override(language):
            send_mail(
                subject=_("TEDx Baghdad tasks: your account"),
                message=render_to_string(template, context),
                from_email=None,
                recipient_list=[address],
            )
    except Exception:  # never break the request because SMTP is down
        logger.exception("Could not send sign-up email")
