"""Role and team boundaries for tasks (IDOR / privilege escalation checks)."""

from django.test import TestCase
from django.urls import reverse

from apps.core.tests.factories import WorldMixin
from apps.tasks.models import Task


class TaskVisibilityTests(WorldMixin, TestCase):
    def test_members_cannot_open_other_teams_tasks(self):
        for user in (self.leader, self.volunteer):
            self.client.force_login(user)
            for name in ("tasks:detail", "tasks:update", "tasks:delete"):
                with self.subTest(user=user.email, view=name):
                    response = self.client.get(reverse(name, args=[self.other_task.pk]))
                    self.assertEqual(response.status_code, 404)

    def test_task_list_only_shows_own_team(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("tasks:list"))
        self.assertIn(self.task, response.context["tasks"])
        self.assertNotIn(self.other_task, response.context["tasks"])

    def test_team_filter_cannot_widen_visibility(self):
        self.client.force_login(self.volunteer)
        response = self.client.get(reverse("tasks:list"), {"team": self.media.pk})
        self.assertNotIn(self.other_task, response.context["tasks"])

    def test_organizer_sees_everything(self):
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("tasks:detail", args=[self.other_task.pk]))
        self.assertEqual(response.status_code, 200)

    def test_volunteer_sees_team_tasks_read_only(self):
        self.client.force_login(self.teammate)
        response = self.client.get(reverse("tasks:detail", args=[self.task.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["form"])
        self.assertFalse(response.context["can_edit"])


class TaskCreatePermissionTests(WorldMixin, TestCase):
    def form_data(self, **overrides):
        data = {
            "title": "Print badges",
            "description": "",
            "assignees": [self.volunteer.pk],
            "priority": "normal",
            "start_date": "",
            "due_at": "2030-01-10T18:00",
        }
        data.update(overrides)
        return data

    def test_volunteer_cannot_create_tasks(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("tasks:create")).status_code, 403)
        response = self.client.post(reverse("tasks:create"), self.form_data())
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Task.objects.filter(title="Print badges").exists())

    def test_leader_creates_task_in_own_team(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("tasks:create"), self.form_data())
        task = Task.objects.get(title="Print badges")
        self.assertRedirects(response, task.get_absolute_url())
        self.assertEqual(task.team, self.speakers)
        self.assertEqual(task.created_by, self.leader)

    def test_leader_cannot_assign_other_teams_member(self):
        self.client.force_login(self.leader)
        response = self.client.post(
            reverse("tasks:create"), self.form_data(assignees=[self.other_volunteer.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("assignees", response.context["form"].errors)
        self.assertFalse(Task.objects.filter(title="Print badges").exists())

    def test_leader_cannot_inject_other_team(self):
        self.client.force_login(self.leader)
        self.client.post(reverse("tasks:create"), self.form_data(team=self.media.pk))
        self.assertEqual(Task.objects.get(title="Print badges").team, self.speakers)

    def test_organizer_assignee_must_match_team(self):
        self.client.force_login(self.organizer)
        response = self.client.post(
            reverse("tasks:create"),
            self.form_data(team=self.media.pk, assignees=[self.other_volunteer.pk, self.volunteer.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("assignees", response.context["form"].errors)

    def test_task_needs_at_least_one_volunteer(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("tasks:create"), self.form_data(assignees=[]))
        self.assertIn("assignees", response.context["form"].errors)

    def test_leader_assigns_several_volunteers(self):
        self.client.force_login(self.leader)
        self.client.post(
            reverse("tasks:create"), self.form_data(assignees=[self.volunteer.pk, self.teammate.pk])
        )
        task = Task.objects.get(title="Print badges")
        self.assertEqual(set(task.assignees.all()), {self.volunteer, self.teammate})

    def test_leader_cannot_slip_outsider_into_volunteer_list(self):
        self.client.force_login(self.leader)
        response = self.client.post(
            reverse("tasks:create"), self.form_data(assignees=[self.volunteer.pk, self.other_volunteer.pk])
        )
        self.assertIn("assignees", response.context["form"].errors)
        self.assertFalse(Task.objects.filter(title="Print badges").exists())

    def test_start_date_after_deadline_rejected(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("tasks:create"), self.form_data(start_date="2030-02-01"))
        self.assertIn("start_date", response.context["form"].errors)


class TaskEditPermissionTests(WorldMixin, TestCase):
    def test_volunteer_cannot_edit_or_delete(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("tasks:update", args=[self.task.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("tasks:delete", args=[self.task.pk])).status_code, 403)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_leader_deletes_own_team_task_with_post_only(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("tasks:delete", args=[self.task.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())
        self.client.post(reverse("tasks:delete", args=[self.task.pk]))
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())

    def test_leader_cannot_delete_other_team_task(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("tasks:delete", args=[self.other_task.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Task.objects.filter(pk=self.other_task.pk).exists())


class FollowUpPermissionTests(WorldMixin, TestCase):
    def test_assignee_posts_follow_up_and_changes_status(self):
        self.client.force_login(self.volunteer)
        url = reverse("tasks:detail", args=[self.task.pk])
        response = self.client.post(url, {"body": "Called the venue", "new_status": "in_progress"})
        self.assertRedirects(response, url)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Task.Status.IN_PROGRESS)
        self.assertEqual(self.task.follow_ups.get().body, "Called the venue")

    def test_every_assigned_volunteer_can_post(self):
        self.task.assignees.add(self.teammate)
        self.client.force_login(self.teammate)
        self.client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "I'll bring the cables"})
        self.assertEqual(self.task.follow_ups.get().author, self.teammate)

    def test_teammate_cannot_post_on_someone_elses_task(self):
        self.client.force_login(self.teammate)
        response = self.client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "hi"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.task.follow_ups.exists())

    def test_cannot_post_on_other_team_task(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("tasks:detail", args=[self.other_task.pk]), {"body": "hi"})
        self.assertEqual(response.status_code, 404)

    def test_blank_follow_up_rejected(self):
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "   "})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.task.follow_ups.exists())

    def test_quick_status_rejects_bad_values(self):
        self.client.force_login(self.leader)
        url = reverse("tasks:quick_status", args=[self.task.pk])
        self.assertEqual(self.client.post(url, {"status": "nonsense"}).status_code, 403)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, Task.Status.TODO)

    def test_follow_up_text_is_escaped(self):
        self.client.force_login(self.volunteer)
        url = reverse("tasks:detail", args=[self.task.pk])
        self.client.post(url, {"body": "<script>alert(1)</script>"})
        response = self.client.get(url)
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")


class StatusPermissionTests(WorldMixin, TestCase):
    """Only team leaders and organizers close (Done) or reopen tasks."""

    def quick(self, user, status):
        self.client.force_login(user)
        response = self.client.post(reverse("tasks:quick_status", args=[self.task.pk]), {"status": status})
        self.task.refresh_from_db()
        return response

    def follow_up(self, user, status):
        self.client.force_login(user)
        response = self.client.post(
            reverse("tasks:detail", args=[self.task.pk]), {"body": "update", "new_status": status}
        )
        self.task.refresh_from_db()
        return response

    def test_volunteer_cannot_mark_done(self):
        self.assertEqual(self.quick(self.volunteer, "done").status_code, 403)
        self.assertEqual(self.task.status, Task.Status.TODO)

    def test_volunteer_cannot_mark_done_through_follow_up_form(self):
        response = self.follow_up(self.volunteer, "done")
        self.assertIn("new_status", response.context["form"].errors)
        self.assertEqual(self.task.status, Task.Status.TODO)
        self.assertFalse(self.task.follow_ups.exists())

    def test_volunteer_cannot_reopen_done_task(self):
        self.task.set_status(Task.Status.DONE)
        self.task.save()
        self.assertEqual(self.quick(self.volunteer, "in_progress").status_code, 403)
        self.assertEqual(self.task.status, Task.Status.DONE)
        # The follow-up form no longer offers a status at all, so a forged value is ignored.
        self.follow_up(self.volunteer, "todo")
        self.assertEqual(self.task.status, Task.Status.DONE)

    def test_volunteer_moves_own_task_and_submits_for_review(self):
        self.follow_up(self.volunteer, "in_progress")
        self.assertEqual(self.task.status, Task.Status.IN_PROGRESS)
        self.follow_up(self.volunteer, "blocked")
        self.assertEqual(self.task.status, Task.Status.BLOCKED)
        self.quick(self.volunteer, "review")
        self.assertEqual(self.task.status, Task.Status.REVIEW)
        self.assertIsNone(self.task.completed_at)

    def test_teammate_not_on_task_cannot_change_status(self):
        self.assertEqual(self.quick(self.teammate, "review").status_code, 403)
        self.assertEqual(self.task.status, Task.Status.TODO)

    def test_leader_approves_and_reopens(self):
        self.quick(self.volunteer, "review")
        self.quick(self.leader, "done")
        self.assertEqual(self.task.status, Task.Status.DONE)
        self.assertIsNotNone(self.task.completed_at)
        self.quick(self.leader, "in_progress")
        self.assertEqual(self.task.status, Task.Status.IN_PROGRESS)
        self.assertIsNone(self.task.completed_at)

    def test_other_team_leader_cannot_close(self):
        self.assertEqual(self.quick(self.other_leader, "done").status_code, 404)

    def test_buttons_match_role(self):
        url = reverse("tasks:detail", args=[self.task.pk])
        self.client.force_login(self.volunteer)
        html = self.client.get(url).content.decode()
        self.assertIn("send for review", html)
        self.assertNotIn("Mark as done", html)
        self.assertNotIn('<option value="done"', html)

        self.client.force_login(self.leader)
        html = self.client.get(url).content.decode()
        self.assertIn("Mark as done", html)

        self.client.force_login(self.teammate)
        html = self.client.get(url).content.decode()
        self.assertNotIn("send for review", html)
        self.assertNotIn("Mark as done", html)
