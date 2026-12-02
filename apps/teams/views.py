from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import Count, Q
from django.utils.translation import gettext as _
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.models import Role
from apps.tasks.models import Task
from apps.tasks.permissions import visible_tasks

from .forms import TeamForm
from .models import Team
from .permissions import can_manage_team


class OrganizerRequiredMixin(UserPassesTestMixin):
    """Only organizers create or rename teams (logged-out users go to login)."""

    def test_func(self):
        return self.request.user.is_organizer


class TeamListView(LoginRequiredMixin, ListView):
    template_name = "teams/team_list.html"
    context_object_name = "teams"

    def get_queryset(self):
        return Team.objects.annotate(
            member_count=Count("members", filter=Q(members__is_active=True), distinct=True),
        )


class TeamDetailView(LoginRequiredMixin, DetailView):
    model = Team
    template_name = "teams/team_detail.html"
    context_object_name = "team"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        team = self.object
        members = team.members.filter(is_active=True).order_by("role", "full_name")
        context["leaders"] = [m for m in members if m.role == Role.LEADER]
        context["volunteers"] = [m for m in members if m.role == Role.VOLUNTEER]
        # Tasks only if the viewer may see this team's tasks.
        tasks = visible_tasks(self.request.user).filter(team=team)
        context["can_see_tasks"] = self.request.user.is_organizer or self.request.user.team_id == team.pk
        context["stats"] = {
            "open": tasks.open().count(),
            "overdue": tasks.overdue().count(),
            "due_soon": tasks.due_soon().count(),
            "done": tasks.filter(status=Task.Status.DONE).count(),
        }
        context["can_manage"] = can_manage_team(self.request.user, team.pk)
        return context


class TeamCreateView(LoginRequiredMixin, OrganizerRequiredMixin, CreateView):
    model = Team
    form_class = TeamForm
    template_name = "teams/team_form.html"

    def form_valid(self, form):
        messages.success(self.request, _("Team created."))
        return super().form_valid(form)


class TeamUpdateView(LoginRequiredMixin, OrganizerRequiredMixin, UpdateView):
    model = Team
    form_class = TeamForm
    template_name = "teams/team_form.html"

    def form_valid(self, form):
        messages.success(self.request, _("Team saved."))
        return super().form_valid(form)
