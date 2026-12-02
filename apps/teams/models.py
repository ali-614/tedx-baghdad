from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Team(models.Model):
    """One of the organizing teams (e.g. Speakers, Media, Logistics)."""

    name = models.CharField(_("name"), max_length=80, unique=True)
    description = models.TextField(_("description"), blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("teams:detail", args=[self.pk])

    @property
    def leaders(self):
        """Active team leaders of this team (a team may have more than one)."""
        from apps.accounts.models import Role

        return self.members.filter(role=Role.LEADER, is_active=True)
