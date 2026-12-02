from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.core.tests.factories import WorldMixin
from apps.notifications.models import Notification


class NotificationTests(WorldMixin, TestCase):
    def test_assignee_notified_when_task_created(self):
        self.client.force_login(self.leader)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("tasks:create"),
                {
                    "title": "Sound check",
                    "description": "",
                    "assignees": [self.volunteer.pk],
                    "priority": "high",
                    "start_date": "",
                    "due_at": "2030-05-01T10:00",
                },
            )
        note = Notification.objects.get(recipient=self.volunteer)
        self.assertEqual(note.kind, Notification.Kind.TASK_ASSIGNED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.volunteer.email])

    def test_follow_up_notifies_leader_not_author(self):
        self.client.force_login(self.volunteer)
        self.client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "Done half"})
        recipients = set(Notification.objects.values_list("recipient", flat=True))
        self.assertEqual(recipients, {self.leader.pk})

    def test_cannot_open_someone_elses_notification(self):
        note = Notification.objects.create(
            recipient=self.leader, kind="follow_up", message="x", task=self.task
        )
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("notifications:open", args=[note.pk]))
        self.assertEqual(response.status_code, 404)
        note.refresh_from_db()
        self.assertFalse(note.is_read)

    def test_open_marks_read_and_redirects_to_task(self):
        note = Notification.objects.create(
            recipient=self.volunteer, kind="due_soon", message="x", task=self.task
        )
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("notifications:open", args=[note.pk]))
        self.assertRedirects(response, self.task.get_absolute_url())
        note.refresh_from_db()
        self.assertTrue(note.is_read)

    def test_open_requires_post(self):
        note = Notification.objects.create(recipient=self.volunteer, kind="due_soon", message="x")
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("notifications:open", args=[note.pk])).status_code, 405)

    def test_list_only_shows_own(self):
        Notification.objects.create(recipient=self.leader, kind="follow_up", message="secret for leader")
        self.client.force_login(self.volunteer)
        self.assertNotContains(self.client.get(reverse("notifications:list")), "secret for leader")

    def test_mark_all_read_only_affects_own(self):
        mine = Notification.objects.create(recipient=self.volunteer, kind="due_soon", message="a")
        theirs = Notification.objects.create(recipient=self.leader, kind="due_soon", message="b")
        self.client.force_login(self.volunteer)
        self.client.post(reverse("notifications:mark_all_read"))
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertTrue(mine.is_read)
        self.assertFalse(theirs.is_read)

    def test_all_assigned_volunteers_notified_on_create(self):
        self.client.force_login(self.leader)
        self.client.post(
            reverse("tasks:create"),
            {
                "title": "Stage crew",
                "description": "",
                "assignees": [self.volunteer.pk, self.teammate.pk],
                "priority": "normal",
                "start_date": "",
                "due_at": "2030-05-01T10:00",
            },
        )
        recipients = set(
            Notification.objects.filter(kind="task_assigned").values_list("recipient", flat=True)
        )
        self.assertEqual(recipients, {self.volunteer.pk, self.teammate.pk})

    def test_adding_a_volunteer_notifies_only_the_new_one_as_assigned(self):
        self.client.force_login(self.leader)
        self.client.post(
            reverse("tasks:update", args=[self.task.pk]),
            {
                "title": self.task.title,
                "description": "",
                "assignees": [self.volunteer.pk, self.teammate.pk],
                "priority": "normal",
                "start_date": "",
                "due_at": "2030-05-01T10:00",
                "status": "todo",
            },
        )
        self.assertEqual(set(self.task.assignees.all()), {self.volunteer, self.teammate})
        assigned = Notification.objects.filter(kind="task_assigned").values_list("recipient", flat=True)
        updated = Notification.objects.filter(kind="task_updated").values_list("recipient", flat=True)
        self.assertEqual(list(assigned), [self.teammate.pk])
        self.assertEqual(list(updated), [self.volunteer.pk])

    def test_follow_up_notifies_other_volunteers_on_the_task(self):
        self.task.assignees.add(self.teammate)
        self.client.force_login(self.volunteer)
        self.client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "Venue booked"})
        recipients = set(Notification.objects.values_list("recipient", flat=True))
        self.assertEqual(recipients, {self.teammate.pk, self.leader.pk})
