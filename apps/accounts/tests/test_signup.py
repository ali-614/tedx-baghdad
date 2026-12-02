"""Self sign-up: "Create an account" on the login page, approved by a team leader."""

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.core.tests.factories import PASSWORD, WorldMixin, image_upload, make_user
from apps.notifications.models import Notification


class SignupTests(WorldMixin, TestCase):
    def setUp(self):
        cache.clear()  # the rate limit lives in the cache

    def sign_up(self, email="new@example.com", team=None, **extra):
        data = {
            "full_name": "New Person",
            "email": email,
            "phone": "",
            "team": (team or self.speakers).pk,
            "password1": PASSWORD,
            "password2": PASSWORD,
            **extra,
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("accounts:signup"), data)

    def test_login_page_links_to_signup(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:signup"))

    def test_signup_creates_inactive_pending_volunteer(self):
        response = self.sign_up()
        self.assertRedirects(response, reverse("accounts:signup_done"))
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_active)
        self.assertTrue(user.signup_pending)
        self.assertEqual(user.role, Role.VOLUNTEER)
        self.assertEqual(user.team, self.speakers)
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_forged_role_fields_are_ignored(self):
        self.sign_up(role=Role.ORGANIZER, is_staff="on", is_superuser="on", is_active="on")
        user = User.objects.get(email="new@example.com")
        self.assertEqual(user.role, Role.VOLUNTEER)
        self.assertFalse(user.is_active or user.is_staff or user.is_superuser)

    def test_pending_account_cannot_log_in_and_is_told_why(self):
        self.sign_up()
        response = self.client.post(
            reverse("accounts:login"), {"username": "new@example.com", "password": PASSWORD}
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "waiting for approval")

    def test_pending_message_needs_the_right_password(self):
        self.sign_up()
        response = self.client.post(
            reverse("accounts:login"), {"username": "new@example.com", "password": "wrong-password"}
        )
        self.assertNotContains(response, "waiting for approval")
        self.assertContains(response, "Incorrect email or password.")

    def test_leaders_of_the_team_and_organizers_are_notified(self):
        self.sign_up()
        notified = set(
            Notification.objects.filter(kind=Notification.Kind.SIGNUP).values_list("recipient", flat=True)
        )
        self.assertEqual(notified, {self.leader.pk, self.organizer.pk})

    def test_existing_email_shows_same_page_and_emails_the_owner(self):
        response = self.sign_up(email="VOL@example.com")
        self.assertRedirects(response, reverse("accounts:signup_done"))
        self.assertEqual(User.objects.filter(email__iexact="vol@example.com").count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["vol@example.com"])
        self.assertIn("already have an account", mail.outbox[0].body)

    def test_weak_or_mismatched_password_is_rejected(self):
        response = self.sign_up(password1="12345678", password2="12345678")
        self.assertEqual(response.status_code, 200)
        response = self.sign_up(password2="Something-else-99")
        self.assertContains(response, "The two passwords are different.")
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    @override_settings(SIGNUP_MAX_PER_HOUR=2)
    def test_rate_limit_per_ip(self):
        self.sign_up(email="a@example.com")
        self.sign_up(email="b@example.com")
        response = self.sign_up(email="c@example.com")
        self.assertContains(response, "Too many sign-up requests")
        self.assertFalse(User.objects.filter(email="c@example.com").exists())

    def test_logged_in_member_is_sent_to_dashboard(self):
        self.client.force_login(self.volunteer)
        self.assertRedirects(self.client.get(reverse("accounts:signup")), reverse("core:dashboard"))

    def test_pending_signups_are_hidden_from_directory(self):
        self.sign_up()
        self.client.force_login(self.volunteer)
        self.assertNotContains(self.client.get(reverse("accounts:member_list")), "New Person")


class SignupReviewTests(WorldMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.pending = make_user(
            "pending@example.com",
            team=cls.speakers,
            full_name="Pending Person",
            is_active=False,
            signup_pending=True,
        )
        cls.pending_media = make_user(
            "pending2@example.com",
            team=cls.media,
            full_name="Media Applicant",
            is_active=False,
            signup_pending=True,
        )

    def review(self, member, decision):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse("accounts:signup_review", args=[member.pk]), {"decision": decision}
            )

    def test_leader_sees_only_own_team_requests(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("accounts:signup_requests"))
        self.assertContains(response, "Pending Person")
        self.assertNotContains(response, "Media Applicant")

    def test_organizer_sees_all_requests(self):
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("accounts:signup_requests"))
        self.assertContains(response, "Pending Person")
        self.assertContains(response, "Media Applicant")

    def test_volunteer_cannot_open_requests_or_review(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("accounts:signup_requests")).status_code, 403)
        self.assertEqual(self.review(self.pending, "approve").status_code, 404)
        self.pending.refresh_from_db()
        self.assertFalse(self.pending.is_active)

    def test_leader_approves_own_team_request(self):
        self.client.force_login(self.leader)
        self.review(self.pending, "approve")
        self.pending.refresh_from_db()
        self.assertTrue(self.pending.is_active)
        self.assertFalse(self.pending.signup_pending)
        self.assertEqual(mail.outbox[-1].to, ["pending@example.com"])
        self.assertIn("approved", mail.outbox[-1].body)

    def test_leader_cannot_review_other_team_request(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.review(self.pending_media, "approve").status_code, 404)
        self.assertEqual(self.review(self.pending_media, "reject").status_code, 404)
        self.assertTrue(User.objects.filter(pk=self.pending_media.pk, is_active=False).exists())

    def test_reject_deletes_request_and_emails(self):
        self.client.force_login(self.leader)
        self.review(self.pending, "reject")
        self.assertFalse(User.objects.filter(pk=self.pending.pk).exists())
        self.assertEqual(mail.outbox[-1].to, ["pending@example.com"])

    def test_deactivated_member_is_not_a_signup_request(self):
        """Reviewing must never touch normal accounts an organizer deactivated."""
        self.volunteer.is_active = False
        self.volunteer.save()
        self.client.force_login(self.leader)
        self.assertEqual(self.review(self.volunteer, "reject").status_code, 404)
        self.assertTrue(User.objects.filter(pk=self.volunteer.pk).exists())

    def test_review_requires_post(self):
        self.client.force_login(self.leader)
        url = reverse("accounts:signup_review", args=[self.pending.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_navbar_shows_waiting_count_to_leader(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, reverse("accounts:signup_requests"))


class SignupPhotoTests(WorldMixin, TestCase):
    def setUp(self):
        cache.clear()

    def sign_up(self, avatar):
        data = {
            "full_name": "Photo Person",
            "email": "photo@example.com",
            "phone": "",
            "team": self.speakers.pk,
            "password1": PASSWORD,
            "password2": PASSWORD,
            "avatar": avatar,
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("accounts:signup"), data)

    def test_photo_is_saved_re_encoded_under_a_random_name(self):
        response = self.sign_up(image_upload())
        self.assertRedirects(response, reverse("accounts:signup_done"))
        user = User.objects.get(email="photo@example.com")
        self.assertTrue(user.avatar.name.startswith("avatars/"))
        self.assertTrue(user.avatar.name.endswith(".jpg"))
        self.assertNotIn("photo.png", user.avatar.name)

    def test_photo_is_optional(self):
        self.sign_up("")
        self.assertFalse(User.objects.get(email="photo@example.com").avatar)

    def test_fake_image_is_rejected(self):
        fake = SimpleUploadedFile("evil.png", b"<?php echo 1; ?>", content_type="image/png")
        response = self.sign_up(fake)
        self.assertContains(response, "Upload a valid JPEG, PNG or WebP image.")
        self.assertFalse(User.objects.filter(email="photo@example.com").exists())

    def test_request_photo_only_visible_to_its_reviewers(self):
        self.sign_up(image_upload())
        user = User.objects.get(email="photo@example.com")
        url = reverse("accounts:avatar", args=[user.pk])
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.other_leader)  # leads another team
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_reject_deletes_the_photo_file(self):
        self.sign_up(image_upload())
        user = User.objects.get(email="photo@example.com")
        name, storage = user.avatar.name, user.avatar.storage
        self.assertTrue(storage.exists(name))
        self.client.force_login(self.leader)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:signup_review", args=[user.pk]), {"decision": "reject"})
        self.assertFalse(storage.exists(name))
