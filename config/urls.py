"""
Top-level URL map. Each app owns its own urls.py:

    /                 -> apps/core           (dashboard)
    /accounts/...     -> apps/accounts       (login, profile, members)
    /teams/...        -> apps/teams
    /tasks/...        -> apps/tasks
    /notifications/   -> apps/notifications
    /<ADMIN_URL>      -> Django admin (superusers only)
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "TEDx Baghdad tasks - admin"
admin.site.site_title = "TEDx Baghdad tasks"

urlpatterns = [
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("teams/", include("apps.teams.urls")),
    path("tasks/", include("apps.tasks.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path(settings.ADMIN_URL, admin.site.urls),
]
