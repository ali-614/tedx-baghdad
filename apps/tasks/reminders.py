"""
Deadline reminders. Run every 15 minutes by cron (free, no service needed):

    */15 * * * *  cd /srv/tedx-system && .venv/bin/python manage.py send_deadline_reminders

  * "Due soon": the deadline is within REMINDER_DUE_SOON_HOURS -> assigned volunteers.
  * "Overdue": the deadline has passed and the task is not done or waiting for review
               -> assigned volunteers and the team's leaders.

Each reminder is sent once per deadline (moving the deadline re-arms it).
Rows are locked while processing, so two overlapping runs never double-send.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateformat import format as date_format
from django.utils.functional import lazy
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Role, User
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Task


@dataclass
class ReminderResult:
    due_soon: int = 0
    overdue: int = 0


def send_deadline_reminders(now=None) -> ReminderResult:
    now = now or timezone.now()
    window_end = now + timedelta(hours=settings.REMINDER_DUE_SOON_HOURS)
    result = ReminderResult()
    open_tasks = Task.objects.needing_reminders().select_related("team").prefetch_related("assignees")

    with transaction.atomic():
        overdue = open_tasks.select_for_update(skip_locked=True, of=("self",)).filter(
            due_at__lte=now, overdue_reminded_at__isnull=True
        )
        for task in overdue:
            leaders = User.objects.filter(team_id=task.team_id, role=Role.LEADER, is_active=True)
            assignees = list(task.assignees.all())
            names = ", ".join(u.full_name for u in assignees) or "—"
            notify(
                [*assignees, *leaders],
                Notification.Kind.OVERDUE,
                format_lazy(_("Overdue: {title} (assigned to {names})"), title=task.title, names=names),
                task=task,
            )
            # An overdue task no longer needs a "due soon" reminder either.
            task.overdue_reminded_at = now
            task.due_soon_reminded_at = task.due_soon_reminded_at or now
            task.save(update_fields=["overdue_reminded_at", "due_soon_reminded_at"])
            result.overdue += 1

    with transaction.atomic():
        due_soon = open_tasks.select_for_update(skip_locked=True, of=("self",)).filter(
            due_at__gt=now, due_at__lte=window_end, due_soon_reminded_at__isnull=True
        )
        for task in due_soon:
            # Lazy so the weekday and month come out in each recipient's language.
            local_due = lazy(date_format, str)(timezone.localtime(task.due_at), "D j M, H:i")
            notify(
                task.assignees.all(),
                Notification.Kind.DUE_SOON,
                format_lazy(_("Deadline soon: {title} is due {due}"), title=task.title, due=local_due),
                task=task,
            )
            task.due_soon_reminded_at = now
            task.save(update_fields=["due_soon_reminded_at"])
            result.due_soon += 1

    return result
