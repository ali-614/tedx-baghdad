from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from apps.core.forms import BootstrapFormMixin
from apps.teams.models import Team

from .models import FollowUp, Task
from .permissions import assignable_members


class TaskForm(BootstrapFormMixin, forms.ModelForm):
    """
    Create / edit a task. Team leaders can only pick their own team and its
    members; organizers can pick any team. The rule is enforced on the server,
    the dropdowns are just a convenience.
    """

    class Meta:
        model = Task
        fields = ["title", "description", "team", "assignees", "priority", "start_date", "due_at", "status"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "due_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "assignees": forms.CheckboxSelectMultiple,
        }
        labels = {"assignees": _("Assigned volunteers")}
        help_texts = {
            "due_at": _("Reminders are sent before this time and when it passes."),
            "assignees": _("Pick one or more members of the task's team."),
        }

    def __init__(self, *args, editor, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        self.fields["assignees"].queryset = assignable_members(editor).order_by("team__name", "full_name")
        self.fields["assignees"].label_from_instance = lambda m: f"{m.full_name} ({m.team})"

        if editor.is_organizer:
            self.fields["team"].queryset = Team.objects.all()
        else:
            # Leaders: the team is always their own.
            del self.fields["team"]
            self.instance.team_id = editor.team_id

        if self.instance.pk is None:
            del self.fields["status"]

    def clean(self):
        cleaned = super().clean()
        team = cleaned.get("team") if "team" in self.fields else self.editor.team
        outsiders = [m for m in cleaned.get("assignees") or [] if m.team_id != getattr(team, "pk", None)]
        if team and outsiders:
            names = ", ".join(m.full_name for m in outsiders)
            self.add_error(
                "assignees",
                _("Only members of %(team)s can be assigned (not: %(names)s).")
                % {"team": team, "names": names},
            )
        return cleaned


class FollowUpForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = FollowUp
        fields = ["body", "new_status"]
        labels = {"body": _("Follow-up"), "new_status": _("Change status to")}
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": _("What's the progress?")})}

    def __init__(self, *args, task: Task, allowed_statuses: list[str], **kwargs):
        super().__init__(*args, **kwargs)
        self.task = task
        # Only offer (and accept) the statuses this user is allowed to set.
        # See apps/tasks/permissions.py::allowed_statuses.
        if allowed_statuses:
            self.fields["new_status"].required = False
            self.fields["new_status"].choices = [("", _("Keep current status"))] + [
                (value, label) for value, label in Task.Status.choices if value in allowed_statuses
            ]
        else:
            del self.fields["new_status"]

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise ValidationError(_("Write something first."))
        return body


class TaskFilterForm(BootstrapFormMixin, forms.Form):
    """GET filters for the task list. Invalid values are simply ignored."""

    q = forms.CharField(required=False, max_length=100, label=_("Search"))
    status = forms.ChoiceField(
        required=False, choices=[("", _("Any status")), ("open", _("Open")), *Task.Status.choices]
    )
    team = forms.ModelChoiceField(required=False, queryset=Team.objects.all(), empty_label=_("All teams"))
    mine = forms.BooleanField(required=False, label=_("Only my tasks"))
    overdue = forms.BooleanField(required=False, label=_("Overdue only"))
