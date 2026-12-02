from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from apps.tasks.models import Task
from apps.tasks.permissions import can_create_tasks, visible_tasks
from apps.teams.models import Team


@login_required
def dashboard(request):
    """
    Home page.
      * everyone: "My tasks" (open tasks assigned to me)
      * leaders:  their team's overdue / due-soon tasks
      * organizers: a per-team overview of every team
    """
    user = request.user
    tasks = visible_tasks(user).select_related("team").prefetch_related("assignees")

    context = {
        "my_tasks": tasks.filter(assignees=user).open().for_display()[:20],
        "can_create": can_create_tasks(user),
    }

    if user.is_leader or user.is_organizer:
        context["review_tasks"] = tasks.filter(status=Task.Status.REVIEW).for_display()[:15]
        context["overdue_tasks"] = tasks.overdue().for_display()[:15]
        context["due_soon_tasks"] = tasks.due_soon().for_display()[:15]
        context["stats"] = {
            "open": tasks.open().count(),
            "overdue": tasks.overdue().count(),
            "due_soon": tasks.due_soon().count(),
            "done": tasks.filter(status=Task.Status.DONE).count(),
        }

    if user.is_organizer:
        now = timezone.now()
        open_q = ~Q(tasks__status=Task.Status.DONE)
        context["team_overview"] = Team.objects.annotate(
            open_count=Count("tasks", filter=open_q),
            overdue_count=Count("tasks", filter=open_q & Q(tasks__due_at__lte=now)),
            done_count=Count("tasks", filter=Q(tasks__status=Task.Status.DONE)),
        )

    return render(request, "core/dashboard.html", context)


def csrf_failure(request, reason=""):
    """Friendly page when a form is submitted with an expired/missing CSRF token."""
    return render(request, "403_csrf.html", status=403)
