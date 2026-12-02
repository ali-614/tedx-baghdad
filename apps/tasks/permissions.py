"""
Task access rules. Views MUST load tasks through `visible_tasks(user)` so a
member can never open another team's task by changing the id in the URL:
such tasks simply do not exist for them (404).

  * Organizers see and manage every task.
  * Team leaders see and manage the tasks of their own team.
  * Volunteers see their team's tasks (read-only overview) and post
    follow-ups on tasks they are assigned to (a task can have several
    assigned volunteers). They move their task between To do, In progress
    and Blocked, and send it to "Waiting for review" when they finish.
    Only leaders and organizers mark a task Done or reopen it.
"""

from apps.accounts.models import User
from apps.teams.permissions import can_manage_team

from .models import Task


def visible_tasks(user: User):
    if not user.is_authenticated or not user.is_active:
        return Task.objects.none()
    if user.is_organizer:
        return Task.objects.all()
    if user.team_id is None:
        return Task.objects.none()
    return Task.objects.filter(team_id=user.team_id)


def can_create_tasks(user: User) -> bool:
    return user.is_authenticated and (user.is_organizer or user.is_leader)


def can_edit_task(user: User, task: Task) -> bool:
    return can_manage_team(user, task.team_id)


def can_post_follow_up(user: User, task: Task) -> bool:
    if task.status == Task.Status.DONE:
        return False
    return can_edit_task(user, task) or (user.is_active and task.is_assigned_to(user))


# Statuses an assigned volunteer may set. "Done" is deliberately missing:
# a leader approves the work. Reopening a finished task is also leader-only.
VOLUNTEER_STATUSES = (
    Task.Status.TODO,
    Task.Status.IN_PROGRESS,
    Task.Status.BLOCKED,
    Task.Status.REVIEW,
)


def allowed_statuses(user: User, task: Task) -> list[str]:
    """The statuses this user may move the task to (never includes the current one)."""
    if can_edit_task(user, task):
        allowed = list(Task.Status.values)
    elif user.is_active and task.is_assigned_to(user) and task.status != Task.Status.DONE:
        allowed = list(VOLUNTEER_STATUSES)
    else:
        allowed = []
    return [status for status in allowed if status != task.status]


def assignable_members(user: User):
    """Members this user may assign tasks to."""
    members = User.objects.filter(is_active=True, team__isnull=False).select_related("team")
    if user.is_organizer:
        return members
    if user.is_leader:
        return members.filter(team_id=user.team_id)
    return User.objects.none()
