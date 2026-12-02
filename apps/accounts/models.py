import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9 \-]{6,19}$",
    message=_("Enter a valid phone number, e.g. +964 770 123 4567."),
)


class Role(models.TextChoices):
    ORGANIZER = "organizer", _("Organizer")
    LEADER = "leader", _("Team leader")
    VOLUNTEER = "volunteer", _("Volunteer")


def avatar_upload_path(instance, filename):
    """Random file names: never trust (or leak) the uploaded name."""
    return f"avatars/{uuid.uuid4().hex}.jpg"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Role.ORGANIZER)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    A member of the organizing team. People log in with their email.

    Roles:
      * organizer - sees and manages everything (event organizers)
      * leader    - manages members and tasks of their own team only
      * volunteer - sees their team's tasks, updates the ones assigned to them
    """

    email = models.EmailField(_("email"), unique=True)
    full_name = models.CharField(_("full name"), max_length=120)
    phone = models.CharField(_("phone"), max_length=20, blank=True, validators=[phone_validator])
    avatar = models.ImageField(_("photo"), upload_to=avatar_upload_path, blank=True)
    role = models.CharField(_("role"), max_length=20, choices=Role.choices, default=Role.VOLUNTEER)
    team = models.ForeignKey(
        "teams.Team",
        verbose_name=_("team"),
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="members",
    )
    email_notifications = models.BooleanField(
        _("email notifications"), default=True, help_text=_("Also send notifications by email.")
    )
    language = models.CharField(
        _("language"),
        max_length=5,
        choices=settings.LANGUAGES,
        default="en",
        help_text=_("Language of the emails you receive. Updated when you switch language."),
    )

    is_active = models.BooleanField(_("active"), default=True)
    # True while a self sign-up waits for a team leader or organizer (see accounts/signup.py).
    signup_pending = models.BooleanField(default=False, editable=False)
    is_staff = models.BooleanField(default=False, help_text="Can open the Django admin site.")
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_user_email_ci"),
        ]

    def __str__(self):
        return self.full_name or self.email

    def get_absolute_url(self):
        return reverse("accounts:member_detail", args=[self.pk])

    def clean(self):
        super().clean()
        self.email = (self.email or "").strip().lower()
        if self.role in (Role.LEADER, Role.VOLUNTEER) and not self.team_id:
            raise ValidationError({"team": _("Team leaders and volunteers must belong to a team.")})

    def save(self, *args, **kwargs):
        # Once an account is active it is no longer a pending sign-up.
        if self.is_active:
            self.signup_pending = False
            if kwargs.get("update_fields") is not None and "is_active" in kwargs["update_fields"]:
                kwargs["update_fields"] = {*kwargs["update_fields"], "signup_pending"}
        super().save(*args, **kwargs)

    # --- Role helpers (use these instead of comparing strings) -------------

    @property
    def is_organizer(self) -> bool:
        return self.is_active and (self.role == Role.ORGANIZER or self.is_superuser)

    @property
    def is_leader(self) -> bool:
        return self.is_active and self.role == Role.LEADER

    @property
    def is_volunteer(self) -> bool:
        return self.is_active and self.role == Role.VOLUNTEER

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split(" ")[0] if self.full_name else self.email
