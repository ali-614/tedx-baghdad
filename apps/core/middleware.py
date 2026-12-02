"""Extra HTTP security headers not covered by Django's SecurityMiddleware."""

from django.conf import settings

# Everything (CSS, JS, images) is served from our own domain, and the
# templates contain no inline <script> or style="" attributes, so the
# policy can be strict. Do not add inline scripts: put JS in static/js/.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data: blob:",  # blob: = preview of a photo before upload
        "style-src 'self'",
        "script-src 'self'",
        "font-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.admin_prefix = "/" + settings.ADMIN_URL.lstrip("/")

    def __call__(self, request):
        response = self.get_response(request)
        # The Django admin ships its own inline scripts/styles, so it is exempt from the CSP.
        if not request.path.startswith(self.admin_prefix):
            response.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            # Pages with members' personal data must not be kept by shared caches.
            response.setdefault("Cache-Control", "private, no-store")
        return response
