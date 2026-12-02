from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    """An in-app notification (the bell in the top bar)."""

    class Kind(models.TextChoices):
        TASK_ASSIGNED = "task_assigned", _("Task assigned")
        TASK_UPDATED = "task_updated", _("Task updated")
        FOLLOW_UP = "follow_up", _("New follow-up")
        DUE_SOON = "due_soon", _("Deadline soon")
        OVERDUE = "overdue", _("Overdue")
        SIGNUP = "signup", _("New sign-up")

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    message = models.CharField(max_length=255)
    task = models.ForeignKey(
        "tasks.Task", on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read", "-created_at"])]

    def __str__(self):
        return self.message

    @property
    def target_url(self) -> str:
        """Where clicking the notification goes. Always an internal URL."""
        if self.task_id:
            return self.task.get_absolute_url()
        if self.kind == self.Kind.SIGNUP:
            return reverse("accounts:signup_requests")
        return ""
