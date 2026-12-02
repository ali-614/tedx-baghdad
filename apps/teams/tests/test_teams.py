from django.test import TestCase
from django.urls import reverse

from apps.core.tests.factories import WorldMixin
from apps.teams.models import Team


class TeamTests(WorldMixin, TestCase):
    def test_only_organizers_create_teams(self):
        for user in (self.leader, self.volunteer):
            self.client.force_login(user)
            response = self.client.post(reverse("teams:create"), {"name": "Hackers"})
            self.assertEqual(response.status_code, 403)
        self.assertFalse(Team.objects.filter(name="Hackers").exists())

        self.client.force_login(self.organizer)
        self.client.post(reverse("teams:create"), {"name": "Logistics"})
        self.assertTrue(Team.objects.filter(name="Logistics").exists())

    def test_leader_cannot_rename_team(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("teams:update", args=[self.speakers.pk]), {"name": "Mine"})
        self.assertEqual(response.status_code, 403)

    def test_other_team_stats_hidden(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("teams:detail", args=[self.media.pk]))
        self.assertFalse(response.context["can_see_tasks"])
        self.assertEqual(response.context["stats"]["open"], 0)
