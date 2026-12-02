"""
Business actions on tasks. Views call these; they handle saving and
notifying the right people, so the rules are in one place and tested.
"""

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
    notify(
        [task.assignee],
        Notification.Kind.TASK_ASSIGNED,
        f"New task from {created_by.full_name}: {task.title}",
        task=task,
        exclude=created_by,
    )
    return task


def update_task(form, edited_by: User) -> Task:
    """Save edits. A moved deadline re-arms reminders; a new assignee is notified."""
    task = form.save(commit=False)
    previous = Task.objects.get(pk=task.pk)

    if "due_at" in form.changed_data:
        task.reset_reminders()
    if "status" in form.changed_data:
        task.set_status(task.status)
    task.save()

    if task.assignee_id != previous.assignee_id:
        notify(
            [task.assignee],
            Notification.Kind.TASK_ASSIGNED,
            f"{edited_by.full_name} assigned you: {task.title}",
            task=task,
            exclude=edited_by,
        )
    elif form.changed_data:
        notify(
            [task.assignee],
            Notification.Kind.TASK_UPDATED,
            f"{edited_by.full_name} updated your task: {task.title}",
            task=task,
            exclude=edited_by,
        )
    return task


def add_follow_up(task: Task, author: User, body: str, new_status: str = "") -> FollowUp:
    follow_up = FollowUp.objects.create(task=task, author=author, body=body, new_status=new_status or "")
    if new_status and new_status != task.status:
        task.set_status(new_status)
        task.save(update_fields=["status", "completed_at", "updated_at"])

    status_note = f" (now {task.get_status_display()})" if new_status else ""
    notify(
        [task.assignee, *_team_leaders(task)],
        Notification.Kind.FOLLOW_UP,
        f"{author.full_name} posted a follow-up on {task.title}{status_note}",
        task=task,
        exclude=author,
    )
    return follow_up


def delete_task(task: Task) -> None:
    task.delete()
