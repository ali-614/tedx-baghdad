"""The dashboard shows each role the right lists and numbers."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse

from apps.core.tests.factories import WorldMixin, make_task
from apps.tasks.models import Task


class DashboardTests(WorldMixin, TestCase):
    def test_volunteer_sees_only_own_tasks_without_numbers(self):
        self.client.force_login(self.volunteer)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, "My open tasks")
        self.assertContains(response, self.task.title)
        self.assertNotContains(response, "stat-strip")
        self.assertNotContains(response, "Waiting for your review")

    def test_leader_sees_own_team_only(self):
        make_task(self.speakers, self.volunteer, title="Late speakers task", due_in=-timedelta(hours=2))
        make_task(self.media, self.other_volunteer, title="Late media task", due_in=-timedelta(hours=2))
        self.client.force_login(self.leader)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, "Late speakers task")
        self.assertNotContains(response, "Late media task")
        self.assertEqual(response.context["stats"]["overdue"], 1)
        self.assertNotIn("team_overview", response.context)

    def test_numbers_link_to_the_filtered_task_list(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, reverse("tasks:list") + "?overdue=on")
        self.assertContains(response, reverse("tasks:list") + "?status=review")

    def test_organizer_team_overview_does_not_count_review_as_overdue(self):
        make_task(self.speakers, self.volunteer, due_in=-timedelta(hours=2), status=Task.Status.REVIEW)
        make_task(self.speakers, self.volunteer, due_in=-timedelta(hours=2))
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("core:dashboard"))
        speakers = next(t for t in response.context["team_overview"] if t.pk == self.speakers.pk)
        self.assertEqual(speakers.overdue_count, 1)
        self.assertEqual(response.context["stats"]["review"], 1)
