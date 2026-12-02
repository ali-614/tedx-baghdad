"""The English / Arabic switch, right-to-left layout and translated notifications."""

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from apps.accounts.models import Role
from apps.core.tests.factories import PASSWORD, WorldMixin, make_user
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.tasks.services import add_follow_up


class LanguageSwitchTests(WorldMixin, TestCase):
    def switch(self, language, next_url="/"):
        return self.client.post(reverse("core:set_language"), {"language": language, "next": next_url})

    def test_english_is_the_default(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, '<html lang="en" dir="ltr"')

    def test_switch_to_arabic_sets_cookie_and_rtl(self):
        response = self.switch("ar", reverse("accounts:login"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "ar")
        page = self.client.get(reverse("accounts:login"))
        self.assertContains(page, '<html lang="ar" dir="rtl"')
        self.assertContains(page, "bootstrap.rtl.min.css")
        self.assertContains(page, "تسجيل الدخول")

    def test_switch_is_saved_on_the_profile(self):
        self.client.force_login(self.volunteer)
        self.switch("ar")
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.language, "ar")

    def test_unknown_language_is_ignored(self):
        response = self.switch("xx")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)

    def test_no_redirect_to_other_websites(self):
        response = self.switch("ar", "https://evil.example.com/")
        self.assertEqual(response["Location"], "/")

    def test_switch_requires_post(self):
        self.assertEqual(self.client.get(reverse("core:set_language")).status_code, 405)

    def test_login_remembers_the_page_language(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
        self.client.post(reverse("accounts:login"), {"username": "vol@example.com", "password": PASSWORD})
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.language, "ar")

    def test_every_main_page_renders_in_arabic(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
        self.client.force_login(self.leader)
        urls = [
            reverse("core:dashboard"),
            reverse("tasks:list"),
            reverse("tasks:create"),
            reverse("tasks:detail", args=[self.task.pk]),
            reverse("accounts:member_list"),
            reverse("accounts:profile"),
            reverse("accounts:signup_requests"),
            reverse("teams:list"),
            reverse("notifications:list"),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'dir="rtl"')


class TranslatedNotificationTests(WorldMixin, TestCase):
    def test_each_member_gets_notifications_in_their_own_language(self):
        arabic_leader = make_user("ar-lead@example.com", role=Role.LEADER, team=self.speakers, language="ar")
        with translation.override("en"):
            add_follow_up(self.task, self.volunteer, "Halfway there", "in_progress")
        english = Notification.objects.get(recipient=self.leader, task=self.task)
        arabic = Notification.objects.get(recipient=arabic_leader, task=self.task)
        self.assertIn("posted a follow-up", english.message)
        self.assertIn("أضاف", arabic.message)
        self.assertIn("قيد التنفيذ", arabic.message)  # the status label is translated too

    def test_plain_text_messages_still_work(self):
        notify([self.volunteer], Notification.Kind.TASK_UPDATED, "Plain text")
        self.assertTrue(Notification.objects.filter(recipient=self.volunteer, message="Plain text").exists())
