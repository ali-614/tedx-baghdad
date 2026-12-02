from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.core.tests.factories import PASSWORD, WorldMixin, image_upload


class LoginTests(WorldMixin, TestCase):
    def login(self, email, password):
        return self.client.post(reverse("accounts:login"), {"username": email, "password": password})

    def test_login_with_email_case_insensitive(self):
        response = self.login("VOL@example.com", PASSWORD)
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_wrong_password_shows_generic_error(self):
        response = self.login("vol@example.com", "wrong")
        self.assertContains(response, "Incorrect email or password.")

    @override_settings(LOGIN_MAX_FAILURES=3)
    def test_lockout_after_repeated_failures(self):
        for _ in range(3):
            self.login("vol@example.com", "wrong")
        response = self.login("vol@example.com", PASSWORD)  # correct password, still locked
        self.assertContains(response, "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_member_cannot_log_in(self):
        self.volunteer.is_active = False
        self.volunteer.save()
        response = self.login("vol@example.com", PASSWORD)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(response.status_code, 200)

    def test_open_redirect_after_login_is_blocked(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=https://evil.example.com/",
            {"username": "vol@example.com", "password": PASSWORD, "next": "https://evil.example.com/"},
        )
        self.assertEqual(response["Location"], reverse("core:dashboard"))

    @override_settings(SITE_URL="https://tasks.tedx.test")
    def test_password_reset_link_uses_site_url_not_host_header(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "vol@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://tasks.tedx.test/accounts/password/reset/", mail.outbox[0].body)


class MemberManagementTests(WorldMixin, TestCase):
    def new_member(self, **overrides):
        data = {"full_name": "New Person", "email": "new@example.com", "phone": "+964 770 000 0000"}
        data.update(overrides)
        return data

    def test_volunteer_cannot_add_members(self):
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("accounts:member_create"), self.new_member())
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    def test_leader_adds_volunteer_to_own_team_only(self):
        self.client.force_login(self.leader)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                reverse("accounts:member_create"),
                self.new_member(role=Role.ORGANIZER, team=self.media.pk),  # tampered fields
            )
        member = User.objects.get(email="new@example.com")
        self.assertEqual(member.role, Role.VOLUNTEER)
        self.assertEqual(member.team, self.speakers)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/password/reset/", mail.outbox[0].body)

    def test_organizer_adds_leader(self):
        self.client.force_login(self.organizer)
        self.client.post(
            reverse("accounts:member_create"),
            self.new_member(role=Role.LEADER, team=self.media.pk, is_active="on"),
        )
        member = User.objects.get(email="new@example.com")
        self.assertEqual((member.role, member.team), (Role.LEADER, self.media))

    def test_duplicate_email_rejected_case_insensitively(self):
        self.client.force_login(self.organizer)
        response = self.client.post(
            reverse("accounts:member_create"),
            self.new_member(email="VOL@example.com", role=Role.VOLUNTEER, team=self.speakers.pk),
        )
        self.assertIn("email", response.context["form"].errors)

    def test_leader_cannot_edit_other_team_or_leaders(self):
        self.client.force_login(self.leader)
        for member in (self.other_volunteer, self.other_leader, self.organizer):
            with self.subTest(member=member.email):
                url = reverse("accounts:member_update", args=[member.pk])
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_leader_edits_own_volunteer_but_not_role(self):
        self.client.force_login(self.leader)
        url = reverse("accounts:member_update", args=[self.volunteer.pk])
        self.client.post(
            url,
            {
                "full_name": "Renamed",
                "email": self.volunteer.email,
                "phone": "",
                "is_active": "on",
                "role": Role.ORGANIZER,
            },
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.full_name, "Renamed")
        self.assertEqual(self.volunteer.role, Role.VOLUNTEER)

    def test_leader_cannot_change_volunteer_email(self):
        self.client.force_login(self.leader)
        url = reverse("accounts:member_update", args=[self.volunteer.pk])
        self.client.post(
            url, {"full_name": "Vol", "email": "leader-owned@example.com", "phone": "", "is_active": "on"}
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.email, "vol@example.com")

    def test_organizer_cannot_edit_superuser(self):
        boss = User.objects.create_superuser(email="root@example.com", password=PASSWORD, full_name="Root")
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(reverse("accounts:member_update", args=[boss.pk])).status_code, 403)

    def test_organizer_cannot_demote_or_deactivate_self(self):
        self.client.force_login(self.organizer)
        url = reverse("accounts:member_update", args=[self.organizer.pk])
        self.client.post(
            url,
            {
                "full_name": "Org",
                "email": self.organizer.email,
                "phone": "",
                "role": Role.VOLUNTEER,
                "team": self.speakers.pk,
            },
        )
        self.organizer.refresh_from_db()
        self.assertEqual(self.organizer.role, Role.ORGANIZER)
        self.assertTrue(self.organizer.is_active)

    def test_volunteer_cannot_edit_anyone_else(self):
        self.client.force_login(self.volunteer)
        url = reverse("accounts:member_update", args=[self.teammate.pk])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_member_page_hides_tasks_viewer_cannot_see(self):
        self.client.force_login(self.leader)
        response = self.client.get(reverse("accounts:member_detail", args=[self.other_volunteer.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.other_task, response.context["tasks"])

    def test_profile_cannot_change_role_team_or_email(self):
        self.client.force_login(self.volunteer)
        self.client.post(
            reverse("accounts:profile"),
            {
                "full_name": "Me",
                "phone": "",
                "role": Role.ORGANIZER,
                "team": self.media.pk,
                "email": "hijack@example.com",
            },
        )
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.full_name, "Me")
        self.assertEqual(self.volunteer.role, Role.VOLUNTEER)
        self.assertEqual(self.volunteer.team, self.speakers)
        self.assertEqual(self.volunteer.email, "vol@example.com")

    def test_invalid_phone_rejected(self):
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("accounts:profile"), {"full_name": "Me", "phone": "call me"})
        self.assertIn("phone", response.context["form"].errors)


class AvatarUploadTests(WorldMixin, TestCase):
    def upload(self, file):
        self.client.force_login(self.volunteer)
        return self.client.post(
            reverse("accounts:profile"), {"full_name": "Vol", "phone": "", "avatar": file}
        )

    def test_valid_image_is_reencoded_as_jpeg(self):
        response = self.upload(image_upload("PNG", size=(2000, 1000)))
        self.assertEqual(response.status_code, 302)
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.avatar.name.startswith("avatars/"))
        self.assertTrue(self.volunteer.avatar.name.endswith(".jpg"))
        from PIL import Image

        with Image.open(self.volunteer.avatar.open("rb")) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertLessEqual(max(img.size), 512)

    def test_non_image_rejected(self):
        fake = SimpleUploadedFile("evil.png", b"<?php system($_GET['c']); ?>", content_type="image/png")
        response = self.upload(fake)
        self.assertIn("avatar", response.context["form"].errors)

    def test_svg_rejected(self):
        svg = SimpleUploadedFile(
            "x.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
            content_type="image/svg+xml",
        )
        response = self.upload(svg)
        self.assertIn("avatar", response.context["form"].errors)

    def test_gif_rejected(self):
        response = self.upload(image_upload("GIF", name="a.gif"))
        self.assertIn("avatar", response.context["form"].errors)

    @override_settings(AVATAR_MAX_BYTES=100)
    def test_oversized_file_rejected(self):
        response = self.upload(image_upload("PNG", size=(300, 300)))
        self.assertIn("avatar", response.context["form"].errors)

    def test_avatar_served_only_to_logged_in_members(self):
        self.upload(image_upload())
        url = reverse("accounts:avatar", args=[self.volunteer.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_profile_photo_is_the_upload_button(self):
        self.client.force_login(self.volunteer)
        html = self.client.get(reverse("accounts:profile")).content.decode()
        # The photo is a <label> for the hidden file input, so clicking it opens the file chooser.
        self.assertIn('<label for="id_avatar" class="avatar-picker-button"', html)
        self.assertIn('type="file" name="avatar" id="id_avatar"', html)
        self.assertIn("js/avatar-picker.js", html)
        self.assertNotIn("Remove photo", html)  # nothing to remove yet

    def test_remove_photo_button_clears_avatar(self):
        self.upload(image_upload())
        self.volunteer.refresh_from_db()
        self.assertTrue(self.volunteer.avatar)
        self.assertContains(self.client.get(reverse("accounts:profile")), "Remove photo")

        self.client.post(reverse("accounts:profile"), {"full_name": "Vol", "phone": "", "avatar-clear": "on"})
        self.volunteer.refresh_from_db()
        self.assertFalse(self.volunteer.avatar)

    def test_saving_profile_without_new_photo_keeps_old_one(self):
        self.upload(image_upload())
        self.volunteer.refresh_from_db()
        old = self.volunteer.avatar.name
        self.client.post(reverse("accounts:profile"), {"full_name": "New name", "phone": ""})
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.avatar.name, old)

    def test_missing_avatar_is_404(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(
            self.client.get(reverse("accounts:avatar", args=[self.teammate.pk])).status_code, 404
        )
