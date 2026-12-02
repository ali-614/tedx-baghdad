from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from apps.core.forms import BootstrapFormMixin
from apps.teams.models import Team

from . import throttling
from .images import process_avatar
from .models import Role, User


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    """Email + password login with brute-force lockout (see throttling.py)."""

    username = forms.EmailField(
        label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"})
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Incorrect email or password.",
        "locked_out": "Too many failed attempts. Please wait 15 minutes or reset your password.",
    }

    def clean(self):
        email = (self.cleaned_data.get("username") or "").strip().lower()
        password = self.cleaned_data.get("password")
        if not email or not password:
            return self.cleaned_data

        if throttling.is_locked_out(email):
            raise ValidationError(self.error_messages["locked_out"], code="locked_out")

        self.user_cache = authenticate(self.request, username=email, password=password)
        if self.user_cache is None:
            throttling.register_failure(email)
            raise self.get_invalid_login_error()

        throttling.reset_failures(email)
        self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data


class AvatarFieldMixin:
    """Validates and re-encodes the uploaded photo (see images.py)."""

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        # Only process freshly uploaded files, not the already-stored one.
        if avatar and hasattr(avatar, "content_type"):
            return process_avatar(avatar)
        return avatar


class ProfileForm(BootstrapFormMixin, AvatarFieldMixin, forms.ModelForm):
    """What members can change about themselves."""

    class Meta:
        model = User
        fields = ["full_name", "phone", "avatar", "email_notifications"]
        widgets = {"avatar": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}


class MemberForm(BootstrapFormMixin, AvatarFieldMixin, forms.ModelForm):
    """
    Add / edit a member. The fields offered depend on who is editing:
    organizers get everything, team leaders only get the basic details and
    the member is always a volunteer of the leader's team.
    """

    class Meta:
        model = User
        fields = ["full_name", "email", "phone", "avatar", "team", "role", "is_active"]
        widgets = {"avatar": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}
        labels = {"is_active": "Active (can log in)"}

    def __init__(self, *args, editor: User, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        self.fields["team"].queryset = Team.objects.all()

        if not editor.is_organizer:
            # Team leaders: fixed team and role; enforced again in clean().
            for name in ("team", "role"):
                del self.fields[name]
            if self.instance.pk is None:
                del self.fields["is_active"]
            else:
                # The email is the login: only organizers may change it, otherwise
                # a leader could redirect a volunteer's password reset to themselves.
                del self.fields["email"]

        if self.instance.pk and self.instance.pk == editor.pk:
            # Nobody can lock themselves out or change their own role here.
            for name in ("role", "is_active", "team"):
                self.fields.pop(name, None)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()  # only runs when the field is shown
        clash = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if clash.exists():
            raise ValidationError("A member with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        if not self.editor.is_organizer:
            self.instance.team_id = self.editor.team_id
            self.instance.role = Role.VOLUNTEER
        return cleaned
