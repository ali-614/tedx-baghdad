"""
Production settings. Everything secret comes from the environment.

Run `python manage.py check --deploy --settings=config.settings.prod`
before every deployment; it should report no issues.
"""

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# HTTPS everywhere.
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)

# Prefix cookie names so browsers enforce Secure + host-only.
SESSION_COOKIE_NAME = "__Host-sessionid"
CSRF_COOKIE_NAME = "__Host-csrftoken"

# Login throttling needs a cache shared by every gunicorn worker.
# The database cache needs no extra service: run `manage.py createcachetable`.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

# Email errors to admins (optional): DJANGO_ADMINS="Name:email,Other:email2"
ADMINS = [tuple(item.split(":", 1)) for item in env.list("DJANGO_ADMINS", default=[]) if ":" in item]

# HSTS preload is a long-term commitment for the whole domain (hard to undo).
# Turn it on with DJANGO_SECURE_HSTS_PRELOAD=true once HTTPS is proven stable;
# until then the related deploy-check warning is silenced on purpose.
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS = ["security.W021"]
