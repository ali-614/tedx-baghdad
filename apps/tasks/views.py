from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import CreateView, ListView, UpdateView

from . import services
from .forms import FollowUpForm, TaskFilterForm, TaskForm
from .models import Task
from .permissions import (
    allowed_statuses,
    can_create_tasks,
    can_edit_task,
    can_post_follow_up,
    visible_tasks,
)


def get_visible_task_or_404(user, pk) -> Task:
    """The ONLY way views load a single task (prevents IDOR)."""
    return get_object_or_404(
        visible_tasks(user).select_related("team", "created_by").prefetch_related("assignees"), pk=pk
    )


class TaskListView(LoginRequiredMixin, ListView):
    template_name = "tasks/task_list.html"
    context_object_name = "tasks"
    paginate_by = 25

    def get_queryset(self):
        user = self.request.user
        qs = visible_tasks(user).select_related("team").prefetch_related("assignees")
        self.filter_form = TaskFilterForm(self.request.GET or None)
        if self.filter_form.is_valid():
            data = self.filter_form.cleaned_data
            if data["q"]:
                qs = qs.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]))
            if data["status"] == "open":
                qs = qs.open()
            elif data["status"]:
                qs = qs.filter(status=data["status"])
            if data["team"]:
                qs = qs.filter(team=data["team"])
            if data["mine"]:
                qs = qs.filter(assignees=user)
            if data["overdue"]:
                qs = qs.overdue()
        return qs.for_display()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if not self.request.user.is_organizer:
            self.filter_form.fields.pop("team", None)
        context["filter_form"] = self.filter_form
        context["can_create"] = can_create_tasks(self.request.user)
        # Keep filters when paging: everything except "page".
        params = self.request.GET.copy()
        params.pop("page", None)
        context["filter_query"] = params.urlencode()
        return context


class TaskCreateView(LoginRequiredMixin, CreateView):
    template_name = "tasks/task_form.html"
    form_class = TaskForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not can_create_tasks(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        assignee = self.request.GET.get("assignee", "")
        if assignee.isdigit():
            initial["assignees"] = [int(assignee)]  # only pre-selects; the form validates it
        return initial

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "editor": self.request.user}

    def form_valid(self, form):
        task = services.create_task(form, created_by=self.request.user)
        count = task.assignees.count()
        messages.success(
            self.request,
            ngettext(
                "Task created and %(count)d volunteer notified.",
                "Task created and %(count)d volunteers notified.",
                count,
            )
            % {"count": count},
        )
        return redirect(task)


class TaskUpdateView(LoginRequiredMixin, UpdateView):
    template_name = "tasks/task_form.html"
    form_class = TaskForm
    context_object_name = "task"

    def get_object(self, queryset=None):
        task = get_visible_task_or_404(self.request.user, self.kwargs["pk"])
        if not can_edit_task(self.request.user, task):
            raise PermissionDenied
        return task

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "editor": self.request.user}

    def form_valid(self, form):
        task = services.update_task(form, edited_by=self.request.user)
        messages.success(self.request, _("Task saved."))
        return redirect(task)


@login_required
@require_http_methods(["GET", "POST"])
def task_detail(request, pk):
    """Task page: details, follow-up history and the follow-up form."""
    task = get_visible_task_or_404(request.user, pk)
    may_follow_up = can_post_follow_up(request.user, task)
    statuses = allowed_statuses(request.user, task)

    form = None
    if request.method == "POST":
        if not may_follow_up:
            raise PermissionDenied
        form = FollowUpForm(request.POST, task=task, allowed_statuses=statuses)
        if form.is_valid():
            services.add_follow_up(
                task, request.user, form.cleaned_data["body"], form.cleaned_data.get("new_status", "")
            )
            messages.success(request, _("Follow-up posted."))
            return redirect(task)
    elif may_follow_up:
        form = FollowUpForm(task=task, allowed_statuses=statuses)

    return render(
        request,
        "tasks/task_detail.html",
        {
            "task": task,
            "follow_ups": task.follow_ups.select_related("author"),
            "form": form,
            "can_edit": can_edit_task(request.user, task),
            "allowed_statuses": statuses,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def task_delete(request, pk):
    """GET shows a confirmation page; POST deletes."""
    task = get_visible_task_or_404(request.user, pk)
    if not can_edit_task(request.user, task):
        raise PermissionDenied
    if request.method == "POST":
        title = task.title
        services.delete_task(task)
        messages.success(request, _("Task “%(title)s” was deleted.") % {"title": title})
        return redirect("tasks:list")
    return render(request, "tasks/task_confirm_delete.html", {"task": task})


@login_required
@require_POST
def task_quick_status(request, pk):
    """One-click status buttons on the task page (Mark as done, Reopen, Submit for review)."""
    task = get_visible_task_or_404(request.user, pk)
    statuses = allowed_statuses(request.user, task)
    if not statuses:
        raise PermissionDenied
    new_status = request.POST.get("status", "")
    if new_status not in statuses:
        raise PermissionDenied  # e.g. a volunteer trying to mark a task Done
    services.add_follow_up(
        task, request.user, f"Changed status to {Task.Status(new_status).label}.", new_status
    )
    return redirect(task)
