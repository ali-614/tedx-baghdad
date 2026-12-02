from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import password_validators_help_texts, validate_password
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from apps.core.forms import BootstrapFormMixin
from apps.teams.models import Team

from . import throttling
from .images import process_avatar
from .models import Role, User, phone_validator


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    """Email + password login with brute-force lockout (see throttling.py)."""

    username = forms.EmailField(
        label=_("Email"), widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"})
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": _("Incorrect email or password."),
        "locked_out": _("Too many failed attempts. Please wait 15 minutes or reset your password."),
        "pending": _("Your account is waiting for approval by a team leader. You will get an email."),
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
            # Explain a pending sign-up, but only to someone who knows its password.
            pending = User.objects.filter(email__iexact=email, signup_pending=True, is_active=False).first()
            if pending is not None and pending.check_password(password):
                raise ValidationError(self.error_messages["pending"], code="pending")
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
        labels = {"is_active": _("Active (can log in)")}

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
            raise ValidationError(_("A member with this email already exists."))
        return email

    def clean(self):
        cleaned = super().clean()
        if not self.editor.is_organizer:
            self.instance.team_id = self.editor.team_id
            self.instance.role = Role.VOLUNTEER
        return cleaned


class SignupForm(BootstrapFormMixin, AvatarFieldMixin, forms.Form):
    """
    "Create an account" on the login page. A plain Form (not a ModelForm) on
    purpose: a ModelForm would say "this email already exists", which tells
    strangers who is registered. See signup.py for the full flow.
    """

    full_name = forms.CharField(label=_("Full name"), max_length=120)
    email = forms.EmailField(label=_("Email"), widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label=_("Phone"), max_length=20, required=False, validators=[phone_validator])
    # Optional. Checked and re-encoded like every other photo (AvatarFieldMixin -> images.py).
    avatar = forms.FileField(
        label=_("Photo"),
        required=False,
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    team = forms.ModelChoiceField(
        label=_("Team"),
        queryset=Team.objects.all(),
        empty_label=_("Choose your team"),
        help_text=_("A leader of this team approves your account."),
    )
    password1 = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label=_("Repeat password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Built per request so the rules appear in the visitor's language.
        self.fields["password1"].help_text = " ".join(password_validators_help_texts())

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if not name:
            raise ValidationError(_("Enter your name."))
        return name

    def clean(self):
        cleaned = super().clean()
        password1, password2 = cleaned.get("password1"), cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", _("The two passwords are different."))
        elif password1:
            candidate = User(email=cleaned.get("email", ""), full_name=cleaned.get("full_name", ""))
            try:
                validate_password(password1, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned
