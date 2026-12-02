from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.tasks.models import Task
from apps.tasks.permissions import can_create_tasks, visible_tasks
from apps.teams.models import Team

# How many tasks each dashboard list shows; "View all" opens the full task list.
PANEL_SIZE = 8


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

    my_tasks = tasks.filter(assignees=user).open()
    context = {
        "my_tasks": my_tasks.for_display()[:PANEL_SIZE],
        "my_count": my_tasks.count(),
        "can_create": can_create_tasks(user),
    }

    if user.is_leader or user.is_organizer:
        review = tasks.filter(status=Task.Status.REVIEW)
        context["review_tasks"] = review.for_display()[:PANEL_SIZE]
        context["overdue_tasks"] = tasks.overdue().for_display()[:PANEL_SIZE]
        context["due_soon_tasks"] = tasks.due_soon().for_display()[:PANEL_SIZE]
        context["stats"] = {
            "open": tasks.open().count(),
            "overdue": tasks.overdue().count(),
            "due_soon": tasks.due_soon().count(),
            "review": review.count(),
            "done": tasks.filter(status=Task.Status.DONE).count(),
        }

    if user.is_organizer:
        now = timezone.now()
        open_q = ~Q(tasks__status=Task.Status.DONE)
        context["team_overview"] = Team.objects.annotate(
            open_count=Count("tasks", filter=open_q),
            # Same rule as Task.is_overdue: tasks waiting for review are not overdue.
            overdue_count=Count(
                "tasks", filter=open_q & ~Q(tasks__status=Task.Status.REVIEW) & Q(tasks__due_at__lte=now)
            ),
            done_count=Count("tasks", filter=Q(tasks__status=Task.Status.DONE)),
            total_count=Count("tasks"),
        ).order_by("name")

    return render(request, "core/dashboard.html", context)


def csrf_failure(request, reason=""):
    """Friendly page when a form is submitted with an expired/missing CSRF token."""
    return render(request, "403_csrf.html", status=403)


@require_POST
def set_language(request):
    """
    The English / العربية switch. Stores the choice in a cookie (read by
    LocaleMiddleware) and, for logged-in members, on their profile so emails
    use the same language. Works on the login page too.
    """
    next_url = request.POST.get("next", "/")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = "/"  # never redirect to another website
    response = redirect(next_url)

    language = request.POST.get("language", "")
    if language not in dict(settings.LANGUAGES):
        return response

    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        language,
        max_age=settings.LANGUAGE_COOKIE_AGE,
        samesite=settings.LANGUAGE_COOKIE_SAMESITE,
        secure=settings.LANGUAGE_COOKIE_SECURE,
        httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
    )
    if request.user.is_authenticated and request.user.language != language:
        request.user.language = language
        request.user.save(update_fields=["language"])
    return response
