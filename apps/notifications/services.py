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

from .models import Notification

logger = logging.getLogger(__name__)


def notify(recipients: Iterable, kind: str, message: str, task=None, exclude=None) -> list[Notification]:
    """Create one notification per recipient (deduplicated, inactive users skipped)."""
    seen, unique = set(), []
    for user in recipients:
        if user is None or not user.is_active or user.pk in seen:
            continue
        if exclude is not None and user.pk == exclude.pk:
            continue
        seen.add(user.pk)
        unique.append(user)

    notifications = Notification.objects.bulk_create(
        [Notification(recipient=u, kind=kind, message=message[:255], task=task) for u in unique]
    )
    email_to = [u for u in unique if u.email_notifications]
    if email_to:
        transaction.on_commit(lambda: _send_emails(email_to, message, task))
    return notifications


def _send_emails(users, message: str, task) -> None:
    link = f"{settings.SITE_URL}{task.get_absolute_url()}" if task else settings.SITE_URL
    emails = [
        EmailMessage(
            subject=f"TEDx Baghdad tasks: {message}"[:150],
            body=render_to_string(
                "notifications/email/notification.txt",
                {"user": u, "message": message, "task": task, "link": link},
            ),
            to=[u.email],  # one email per person: addresses are never shared
        )
        for u in users
    ]
    try:
        with get_connection() as connection:
            connection.send_messages(emails)
    except Exception:
        logger.exception("Could not send %d notification email(s)", len(emails))
