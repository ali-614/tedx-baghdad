from django.core.management.base import BaseCommand

from apps.tasks.reminders import send_deadline_reminders


class Command(BaseCommand):
    help = "Send 'deadline soon' and 'overdue' reminders (run every 15 minutes from cron)."

    def handle(self, *args, **options):
        result = send_deadline_reminders()
        self.stdout.write(f"Sent {result.due_soon} due-soon and {result.overdue} overdue reminder(s).")
