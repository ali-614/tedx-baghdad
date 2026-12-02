from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.tests.factories import WorldMixin, make_task
from apps.notifications.models import Notification
from apps.tasks.models import Task
from apps.tasks.reminders import send_deadline_reminders


class ReminderTests(WorldMixin, TestCase):
    def test_due_soon_reminder_sent_once(self):
        task = make_task(self.speakers, self.volunteer, due_in=timedelta(hours=5), title="Soon")
        with self.captureOnCommitCallbacks(execute=True):
            result = send_deadline_reminders()
        self.assertEqual(result.due_soon, 1)
        self.assertTrue(
            Notification.objects.filter(recipient=self.volunteer, task=task, kind="due_soon").exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.volunteer.email])

        # Second run: nothing new.
        self.assertEqual(send_deadline_reminders().due_soon, 0)

    def test_overdue_notifies_assignee_and_leader(self):
        task = make_task(self.speakers, self.volunteer, due_in=timedelta(hours=-1), title="Late")
        result = send_deadline_reminders()
        self.assertEqual(result.overdue, 1)
        recipients = set(
            Notification.objects.filter(task=task, kind="overdue").values_list("recipient", flat=True)
        )
        self.assertEqual(recipients, {self.volunteer.pk, self.leader.pk})
        self.assertEqual(send_deadline_reminders().overdue, 0)

    def test_reminders_reach_every_assigned_volunteer(self):
        task = make_task(
            self.speakers, [self.volunteer, self.teammate], due_in=timedelta(hours=-1), title="Late"
        )
        send_deadline_reminders()
        recipients = set(
            Notification.objects.filter(task=task, kind="overdue").values_list("recipient", flat=True)
        )
        self.assertEqual(recipients, {self.volunteer.pk, self.teammate.pk, self.leader.pk})

    def test_tasks_waiting_for_review_get_no_reminders(self):
        make_task(self.speakers, self.volunteer, due_in=timedelta(hours=-1), status=Task.Status.REVIEW)
        make_task(self.speakers, self.volunteer, due_in=timedelta(hours=2), status=Task.Status.REVIEW)
        result = send_deadline_reminders()
        self.assertEqual((result.due_soon, result.overdue), (0, 0))

    def test_done_and_far_tasks_are_ignored(self):
        make_task(self.speakers, self.volunteer, due_in=timedelta(hours=-1), status=Task.Status.DONE)
        make_task(self.speakers, self.volunteer, due_in=timedelta(days=10))
        result = send_deadline_reminders()
        self.assertEqual((result.due_soon, result.overdue), (0, 0))

    def test_moving_the_deadline_rearms_reminders(self):
        task = make_task(self.speakers, self.volunteer, due_in=timedelta(hours=2), title="Move me")
        send_deadline_reminders()
        task.refresh_from_db()
        self.assertIsNotNone(task.due_soon_reminded_at)

        self.client.force_login(self.leader)
        new_due = timezone.localtime(timezone.now() + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(
            reverse("tasks:update", args=[task.pk]),
            {
                "title": task.title,
                "description": "",
                "assignees": [self.volunteer.pk],
                "priority": "normal",
                "start_date": "",
                "due_at": new_due,
                "status": "todo",
            },
        )
        task.refresh_from_db()
        self.assertIsNone(task.due_soon_reminded_at)
        self.assertEqual(send_deadline_reminders().due_soon, 1)

    def test_no_email_when_member_opted_out(self):
        self.volunteer.email_notifications = False
        self.volunteer.save()
        make_task(self.speakers, self.volunteer, due_in=timedelta(hours=3))
        with self.captureOnCommitCallbacks(execute=True):
            send_deadline_reminders()
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(Notification.objects.filter(recipient=self.volunteer).exists())

    def test_management_command_runs(self):
        out = StringIO()
        call_command("send_deadline_reminders", stdout=out)
        self.assertIn("reminder", out.getvalue())
