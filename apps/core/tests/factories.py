"""Small helpers to create test data. Shared by every app's tests."""

from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.accounts.models import Role, User
from apps.tasks.models import Task
from apps.teams.models import Team

PASSWORD = "Correct-Horse-42!"


def make_team(name="Speakers"):
    return Team.objects.create(name=name)


def make_user(email, role=Role.VOLUNTEER, team=None, **extra):
    return User.objects.create_user(
        email=email,
        password=PASSWORD,
        full_name=extra.pop("full_name", email.split("@")[0].title()),
        role=role,
        team=team,
        **extra,
    )


def make_task(team, assignees, created_by=None, due_in=timedelta(days=3), **extra):
    """`assignees` is one member or a list of members."""
    task = Task.objects.create(
        title=extra.pop("title", "Book the venue"),
        team=team,
        created_by=created_by,
        due_at=timezone.now() + due_in,
        **extra,
    )
    task.assignees.set(assignees if isinstance(assignees, list | tuple) else [assignees])
    return task


def image_upload(fmt="PNG", size=(50, 50), name="photo.png"):
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


class WorldMixin:
    """Two teams, each with a leader and volunteers, plus one organizer."""

    @classmethod
    def setUpTestData(cls):
        cls.speakers = make_team("Speakers")
        cls.media = make_team("Media")
        cls.organizer = make_user("org@example.com", role=Role.ORGANIZER)
        cls.leader = make_user("lead@example.com", role=Role.LEADER, team=cls.speakers)
        cls.volunteer = make_user("vol@example.com", team=cls.speakers)
        cls.teammate = make_user("mate@example.com", team=cls.speakers)
        cls.other_leader = make_user("lead2@example.com", role=Role.LEADER, team=cls.media)
        cls.other_volunteer = make_user("vol2@example.com", team=cls.media)
        cls.task = make_task(cls.speakers, cls.volunteer, created_by=cls.leader)
        cls.other_task = make_task(
            cls.media, cls.other_volunteer, created_by=cls.other_leader, title="Film the rehearsal"
        )
