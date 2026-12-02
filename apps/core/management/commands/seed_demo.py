"""
Fill a local database with fake teams, members and tasks to try the app.

    python manage.py seed_demo

Refuses to run unless DEBUG is on, so it can never touch production data.
Every demo account uses the password printed at the end.
"""

import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.tasks.models import FollowUp, Task
from apps.teams.models import Team

TEAMS = [
    "Speakers",
    "Curation",
    "Media",
    "Design",
    "Marketing",
    "Logistics",
    "Partnerships",
    "Hospitality",
    "Tech & Stage",
    "Volunteers",
]
FIRST = [
    "Ali",
    "Sara",
    "Omar",
    "Noor",
    "Hassan",
    "Zainab",
    "Mustafa",
    "Fatima",
    "Yousif",
    "Maryam",
    "Ahmed",
    "Huda",
]
LAST = ["Al-Jubouri", "Kareem", "Hadi", "Salman", "Abbas", "Mahdi", "Jawad", "Rasheed"]
TASKS = [
    "Confirm speaker travel",
    "Design the stage backdrop",
    "Book rehearsal room",
    "Draft social media plan",
    "Print attendee badges",
    "Collect sponsor logos",
    "Prepare volunteer schedule",
    "Test microphones",
    "Write speaker bios",
    "Order water and snacks",
    "Film teaser video",
    "Send partner invitations",
]
DEMO_PASSWORD = "tedx-demo-2026"  # noqa: S105 - local demo accounts only


class Command(BaseCommand):
    help = "Create demo teams, members and tasks (development only)."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG on (development settings).")
        if Team.objects.exists():
            raise CommandError("The database already has teams; seed_demo only fills an empty database.")

        rng = random.Random(7)  # noqa: S311 - demo data, not security related
        now = timezone.now()
        organizer = User.objects.create_user(
            "organizer@demo.test", DEMO_PASSWORD, full_name="Demo Organizer", role=Role.ORGANIZER
        )
        n = 0
        for team_name in TEAMS:
            team = Team.objects.create(name=team_name, description=f"The {team_name} team.")
            members = []
            for i in range(11):  # 1 leader + 10 volunteers
                n += 1
                members.append(
                    User.objects.create_user(
                        f"{'leader' if i == 0 else 'vol'}{n}@demo.test",
                        DEMO_PASSWORD,
                        full_name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                        phone=f"+964 770 {rng.randint(100, 999)} {rng.randint(1000, 9999)}",
                        role=Role.LEADER if i == 0 else Role.VOLUNTEER,
                        team=team,
                    )
                )
            leader, volunteers = members[0], members[1:]
            for title in rng.sample(TASKS, 5):
                task = Task.objects.create(
                    title=title,
                    team=team,
                    created_by=leader,
                    due_at=now + timedelta(hours=rng.randint(-48, 24 * 14)),
                    start_date=timezone.localdate(now),
                    priority=rng.choice(Task.Priority.values),
                    status=rng.choice([Task.Status.TODO, Task.Status.IN_PROGRESS, Task.Status.DONE]),
                )
                helpers = rng.sample(volunteers, rng.randint(1, 3))
                task.assignees.set(helpers)
                FollowUp.objects.create(task=task, author=helpers[0], body="Started working on this.")

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {len(TEAMS)} teams and {User.objects.count()} members.\n"
                f"Log in as {organizer.email}, leader1@demo.test or vol2@demo.test "
                f"with password: {DEMO_PASSWORD}"
            )
        )
