from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_GET
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.tasks.permissions import visible_tasks
from apps.teams.models import Team

from . import services
from .forms import LoginForm, MemberForm, ProfileForm
from .models import Role, User
from .permissions import can_add_members, can_edit_member

# --- Authentication -----------------------------------------------------------


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/email/password_reset.txt"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def get_extra_email_context(self):
        # Build links from SITE_URL, never from the request's Host header.
        return {"site_url": settings.SITE_URL}

    def form_valid(self, form):
        self.extra_email_context = self.get_extra_email_context()
        return super().form_valid(form)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        messages.success(self.request, "Your password was changed.")
        return super().form_valid(form)


# --- Members directory --------------------------------------------------------


class MemberListView(LoginRequiredMixin, ListView):
    """Everyone can see the directory (photo, name, email, phone, team)."""

    template_name = "accounts/member_list.html"
    context_object_name = "members"
    paginate_by = 24

    def get_queryset(self):
        qs = User.objects.select_related("team").filter(is_active=True)
        if self.request.user.is_organizer and self.request.GET.get("inactive") == "1":
            qs = User.objects.select_related("team").filter(is_active=False)

        query = self.request.GET.get("q", "").strip()[:100]
        if query:
            qs = qs.filter(Q(full_name__icontains=query) | Q(email__icontains=query))

        team = self.request.GET.get("team", "")
        if team.isdigit():
            qs = qs.filter(team_id=int(team))

        role = self.request.GET.get("role", "")
        if role in Role.values:
            qs = qs.filter(role=role)
        return qs.order_by("team__name", "role", "full_name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            teams=Team.objects.all(),
            roles=Role.choices,
            can_add=can_add_members(self.request.user),
            query=self.request.GET.get("q", ""),
            selected_team=self.request.GET.get("team", ""),
            selected_role=self.request.GET.get("role", ""),
        )
        return context


class MemberDetailView(LoginRequiredMixin, DetailView):
    template_name = "accounts/member_detail.html"
    context_object_name = "member"

    def get_queryset(self):
        if self.request.user.is_organizer:
            return User.objects.select_related("team")
        return User.objects.select_related("team").filter(is_active=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.object
        # Only tasks the *viewer* is allowed to see (prevents data leaks).
        context["tasks"] = (
            visible_tasks(self.request.user)
            .filter(assignees=member)
            .select_related("team")
            .prefetch_related("assignees")
            .for_display()[:50]
        )
        context["can_edit"] = can_edit_member(self.request.user, member)
        return context


class MemberCreateView(LoginRequiredMixin, CreateView):
    template_name = "accounts/member_form.html"
    form_class = MemberForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not can_add_members(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "editor": self.request.user}

    def form_valid(self, form):
        self.object = services.create_member(form, invited_by=self.request.user)
        messages.success(
            self.request, f"{self.object.full_name} was added and invited by email to set a password."
        )
        return redirect(self.object.get_absolute_url())


class MemberUpdateView(LoginRequiredMixin, UpdateView):
    template_name = "accounts/member_form.html"
    form_class = MemberForm
    context_object_name = "member"

    def get_object(self, queryset=None):
        member = get_object_or_404(User, pk=self.kwargs["pk"])
        if not can_edit_member(self.request.user, member):
            raise PermissionDenied
        self._old_avatar = member.avatar.name
        return member

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "editor": self.request.user}

    def form_valid(self, form):
        response = super().form_valid(form)
        services.replace_avatar(self._old_avatar, self.object)
        messages.success(self.request, "Member details saved.")
        return response


class ProfileView(LoginRequiredMixin, UpdateView):
    """The logged-in member edits their own profile."""

    template_name = "accounts/profile.html"
    form_class = ProfileForm

    def get_object(self, queryset=None):
        self._old_avatar = self.request.user.avatar.name
        return self.request.user

    def get_context_data(self, **kwargs):
        # The photo picker checks the size in the browser before uploading.
        return {**super().get_context_data(**kwargs), "avatar_max_bytes": settings.AVATAR_MAX_BYTES}

    def form_valid(self, form):
        response = super().form_valid(form)
        services.replace_avatar(self._old_avatar, self.object)
        messages.success(self.request, "Your profile was saved.")
        return response

    def get_success_url(self):
        return reverse("accounts:profile")


@login_required
@require_GET
def avatar(request, pk):
    """
    Serve a profile photo to logged-in members only.

    Photos are never exposed under a public /media/ URL. The file name comes
    from the database, never from the URL, so path traversal is impossible.
    """
    member = get_object_or_404(User, pk=pk)
    if not member.avatar:
        raise Http404
    try:
        handle = member.avatar.open("rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    response = FileResponse(handle, content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=3600"
    response["Content-Disposition"] = "inline"
    return response
