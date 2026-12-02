from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class TaskQuerySet(models.QuerySet):
    def open(self):
        return self.exclude(status=Task.Status.DONE)

    def needing_reminders(self):
        """Tasks still being worked on (finished or submitted tasks get no reminders)."""
        return self.exclude(status__in=[Task.Status.DONE, Task.Status.REVIEW])

    def overdue(self):
        return self.needing_reminders().filter(due_at__lte=timezone.now())

    def due_soon(self):
        now = timezone.now()
        window = timedelta(hours=settings.REMINDER_DUE_SOON_HOURS)
        return self.needing_reminders().filter(due_at__gt=now, due_at__lte=now + window)

    def for_display(self):
        """Open tasks first (earliest deadline on top), finished tasks last."""
        done_last = models.Case(models.When(status=Task.Status.DONE, then=1), default=0)
        return self.order_by(done_last, "due_at")


class Task(models.Model):
    """A piece of work a team leader gives to one or more members of their team."""

    class Status(models.TextChoices):
        TODO = "todo", _("To do")
        IN_PROGRESS = "in_progress", _("In progress")
        BLOCKED = "blocked", _("Blocked")
        REVIEW = "review", _("Waiting for review")  # volunteer finished; a leader checks it
        DONE = "done", _("Done")

    class Priority(models.TextChoices):
        LOW = "low", _("Low")
        NORMAL = "normal", _("Normal")
        HIGH = "high", _("High")

    title = models.CharField(_("title"), max_length=200)
    description = models.TextField(_("description"), blank=True, max_length=5000)
    team = models.ForeignKey(
        "teams.Team", verbose_name=_("team"), on_delete=models.PROTECT, related_name="tasks"
    )
    assignees = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        verbose_name=_("assigned volunteers"),
        related_name="assigned_tasks",
        help_text=_("Pick one or more members of the task's team."),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_tasks",
    )

    # Timeline
    start_date = models.DateField(_("start date"), null=True, blank=True)
    due_at = models.DateTimeField(_("deadline"))

    status = models.CharField(_("status"), max_length=20, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(
        _("priority"), max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Set by the reminder job so each reminder goes out once per deadline.
    due_soon_reminded_at = models.DateTimeField(null=True, blank=True, editable=False)
    overdue_reminded_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = TaskQuerySet.as_manager()

    class Meta:
        ordering = ["due_at"]
        indexes = [
            models.Index(fields=["team", "status"]),
            models.Index(fields=["status", "due_at"]),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("tasks:detail", args=[self.pk])

    def clean(self):
        super().clean()
        if self.start_date and self.due_at and self.start_date > timezone.localdate(self.due_at):
            raise ValidationError({"start_date": _("The start date must be on or before the deadline.")})

    def is_assigned_to(self, user) -> bool:
        # Iterating .all() reuses prefetched assignees instead of a new query.
        return any(member.pk == user.pk for member in self.assignees.all())

    # --- State helpers -------------------------------------------------------

    @property
    def is_open(self) -> bool:
        return self.status != self.Status.DONE

    @property
    def is_overdue(self) -> bool:
        """Deadline passed and the work was not finished or submitted for review."""
        return self.status not in (self.Status.DONE, self.Status.REVIEW) and self.due_at <= timezone.now()

    @property
    def is_due_soon(self) -> bool:
        window = timedelta(hours=settings.REMINDER_DUE_SOON_HOURS)
        return (
            self.status not in (self.Status.DONE, self.Status.REVIEW)
            and not self.is_overdue
            and self.due_at <= timezone.now() + window
        )

    def set_status(self, status: str) -> None:
        """Change status and keep `completed_at` consistent."""
        self.status = status
        self.completed_at = timezone.now() if status == self.Status.DONE else None

    def reset_reminders(self) -> None:
        """Call when the deadline moves so reminders are sent again."""
        self.due_soon_reminded_at = None
        self.overdue_reminded_at = None


class FollowUp(models.Model):
    """A progress update or comment on a task, optionally changing its status."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="follow_ups")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="follow_ups"
    )
    body = models.TextField(_("follow-up"), max_length=2000)
    new_status = models.CharField(
        _("change status to"), max_length=20, choices=Task.Status.choices, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Follow-up on {self.task} by {self.author}"
