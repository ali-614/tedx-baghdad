from django.test import TestCase
from django.urls import reverse

from .factories import WorldMixin


class LoginRequiredTests(WorldMixin, TestCase):
    """Every page except login / password reset needs a logged-in member."""

    def test_pages_redirect_anonymous_users_to_login(self):
        urls = [
            reverse("core:dashboard"),
            reverse("tasks:list"),
            reverse("tasks:create"),
            reverse("tasks:detail", args=[self.task.pk]),
            reverse("teams:list"),
            reverse("teams:detail", args=[self.speakers.pk]),
            reverse("accounts:member_list"),
            reverse("accounts:member_detail", args=[self.volunteer.pk]),
            reverse("accounts:avatar", args=[self.volunteer.pk]),
            reverse("accounts:profile"),
            reverse("notifications:list"),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(reverse("accounts:login")))


class SecurityHeaderTests(WorldMixin, TestCase):
    def test_strict_headers_on_app_pages(self):
        self.client.force_login(self.volunteer)
        response = self.client.get(reverse("core:dashboard"))
        self.assertIn("script-src 'self'", response["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        # Photo previews use blob: URLs; scripts must still be same-origin only.
        self.assertIn("img-src 'self' data: blob:", response["Content-Security-Policy"])
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_templates_have_no_inline_scripts_or_styles(self):
        """The CSP blocks inline code, so the pages must not rely on any."""
        self.client.force_login(self.leader)
        pages = [
            reverse("core:dashboard"),
            reverse("tasks:detail", args=[self.task.pk]),
            reverse("tasks:create"),
            reverse("accounts:member_list"),
            reverse("accounts:profile"),
        ]
        for url in pages:
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertNotIn("<script>", html)
                self.assertNotIn(' style="', html)
                self.assertNotIn(" onclick=", html)

    def test_logout_requires_post(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)

    def test_csrf_is_enforced(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.volunteer)
        response = client.post(reverse("tasks:detail", args=[self.task.pk]), {"body": "hello"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.task.follow_ups.exists())


class DashboardTests(WorldMixin, TestCase):
    def test_volunteer_dashboard_shows_only_own_team(self):
        self.client.force_login(self.volunteer)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, self.task.title)
        self.assertNotIn(self.other_task, response.context["my_tasks"])

    def test_organizer_sees_team_overview(self):
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, "All teams")
        self.assertContains(response, "Media")
