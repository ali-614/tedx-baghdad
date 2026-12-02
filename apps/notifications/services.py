"""
Send notifications: always in-app, plus email for members who keep email
notifications on. Email goes through whatever SMTP server is configured
(free options are listed in the README). Emails are sent after the database
transaction commits, and an SMTP failure never breaks the user's request.
"""

import logging
from collections.abc import Iterable

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _

from .models import Notification

logger = logging.getLogger(__name__)


def notify(recipients: Iterable, kind: str, message, task=None, exclude=None) -> list[Notification]:
    """
    Create one notification per recipient (deduplicated, inactive users skipped).

    `message` should be a lazy translation, e.g.
        format_lazy(_("New task: {title}"), title=task.title)
    so each person gets it in their own language (User.language).
    """
    seen, unique = set(), []
    for user in recipients:
        if user is None or not user.is_active or user.pk in seen:
            continue
        if exclude is not None and user.pk == exclude.pk:
            continue
        seen.add(user.pk)
        unique.append(user)

    notifications, emails = [], []
    for user in unique:
        with translation.override(user.language):
            text = str(message)[:255]
            notification = Notification(recipient=user, kind=kind, message=text, task=task)
            notifications.append(notification)
            if user.email_notifications:
                emails.append(_build_email(user, text, notification))

    Notification.objects.bulk_create(notifications)
    if emails:
        transaction.on_commit(lambda: _send(emails))
    return notifications


def _build_email(user, text: str, notification: Notification) -> EmailMessage:
    """Render one email in the recipient's language (called inside translation.override)."""
    link = f"{settings.SITE_URL}{notification.target_url or reverse('notifications:list')}"
    return EmailMessage(
        subject=(_("TEDx Baghdad tasks") + ": " + text)[:150],
        body=render_to_string(
            "notifications/email/notification.txt",
            {"user": user, "message": text, "task": notification.task, "link": link},
        ),
        to=[user.email],  # one email per person: addresses are never shared
    )


def _send(emails: list[EmailMessage]) -> None:
    try:
        with get_connection() as connection:
            connection.send_messages(emails)
    except Exception:
        logger.exception("Could not send %d notification email(s)", len(emails))
