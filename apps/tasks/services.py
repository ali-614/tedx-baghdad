"""
Business actions on tasks. Views call these; they handle saving and
notifying the right people, so the rules are in one place and tested.
"""

from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Role, User
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import FollowUp, Task


def _team_leaders(task: Task):
    return User.objects.filter(team_id=task.team_id, role=Role.LEADER, is_active=True)


def create_task(form, created_by: User) -> Task:
    task = form.save(commit=False)
    task.created_by = created_by
    task.save()
    form.save_m2m()  # saves the assignees
    notify(
        task.assignees.all(),
        Notification.Kind.TASK_ASSIGNED,
        format_lazy(_("New task from {name}: {title}"), name=created_by.full_name, title=task.title),
        task=task,
        exclude=created_by,
    )
    return task


def update_task(form, edited_by: User) -> Task:
    """
    Save edits. A moved deadline re-arms reminders. Newly added volunteers get
    an "assigned" notification; volunteers already on the task get "updated".
    """
    previous_ids = set(form.instance.assignees.values_list("pk", flat=True))
    task = form.save(commit=False)

    if "due_at" in form.changed_data:
        task.reset_reminders()
    if "status" in form.changed_data:
        task.set_status(task.status)
    task.save()
    form.save_m2m()

    assignees = list(task.assignees.all())
    added = [u for u in assignees if u.pk not in previous_ids]
    kept = [u for u in assignees if u.pk in previous_ids]
    if added:
        notify(
            added,
            Notification.Kind.TASK_ASSIGNED,
            format_lazy(_("{name} assigned you: {title}"), name=edited_by.full_name, title=task.title),
            task=task,
            exclude=edited_by,
        )
    if kept and form.changed_data:
        notify(
            kept,
            Notification.Kind.TASK_UPDATED,
            format_lazy(_("{name} updated your task: {title}"), name=edited_by.full_name, title=task.title),
            task=task,
            exclude=edited_by,
        )
    return task


def add_follow_up(task: Task, author: User, body: str, new_status: str = "") -> FollowUp:
    follow_up = FollowUp.objects.create(task=task, author=author, body=body, new_status=new_status or "")
    if new_status and new_status != task.status:
        task.set_status(new_status)
        task.save(update_fields=["status", "completed_at", "updated_at"])

    if new_status:
        # Status label stays lazy so each person reads it in their own language.
        message = format_lazy(
            _("{name} posted a follow-up on {title} (now {status})"),
            name=author.full_name,
            title=task.title,
            status=Task.Status(new_status).label,
        )
    else:
        message = format_lazy(
            _("{name} posted a follow-up on {title}"), name=author.full_name, title=task.title
        )
    notify(
        [*task.assignees.all(), *_team_leaders(task)],
        Notification.Kind.FOLLOW_UP,
        message,
        task=task,
        exclude=author,
    )
    return follow_up


def delete_task(task: Task) -> None:
    task.delete()
