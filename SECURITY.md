# Security notes

This document lists the protections in the app and where to find each one,
so reviewers can check them quickly. Most items have a test in `apps/*/tests/`.

## Authentication
| Protection | Where |
|---|---|
| Members are invited by an organizer or leader, or ask for an account on the login page | `apps/accounts/services.py::create_member`, `apps/accounts/signup.py` |
| Self sign-up creates an **inactive** volunteer account; it cannot log in until a leader of the chosen team (or an organizer) approves it | `apps/accounts/signup.py::request_account` (tested) |
| The sign-up form only accepts name, email, phone, team and password; forged `role`, `is_staff`, `is_active` fields are ignored | `apps/accounts/forms.py::SignupForm` (tested) |
| Sign-up never reveals whether an email is registered: same page either way, and the real owner gets an email | `apps/accounts/signup.py::request_account` (tested) |
| Sign-up requests are limited per IP address (`SIGNUP_MAX_PER_HOUR`, default 20) | `apps/accounts/signup.py::is_rate_limited` (tested) |
| A photo sent with a sign-up goes through the same checks and re-encoding as profile photos, and only that request's reviewers can open it | `apps/accounts/forms.py::SignupForm`, `apps/accounts/views.py::avatar` (tested) |
| Leaders only see and review requests for their own team; other teams' requests are a 404; approve/reject is POST-only | `apps/accounts/signup.py::reviewable_signups` (tested) |
| "Waiting for approval" is only shown after the correct password, so it can't be used to discover emails | `apps/accounts/forms.py::LoginForm` (tested) |
| Invitation and reset links are single-use Django tokens, valid 3 days | `PASSWORD_RESET_TIMEOUT` in `config/settings/base.py` |
| Reset links are built from `SITE_URL`, never from the `Host` header | `apps/accounts/views.py::PasswordResetView` |
| Password reset does not reveal whether an email exists | Django's `PasswordResetView` |
| Passwords: min 10 chars, not common, not numeric, not similar to the profile | `AUTH_PASSWORD_VALIDATORS` |
| Brute-force lockout: 5 failures per email lock that email for 15 minutes | `apps/accounts/throttling.py` (tested) |
| Same "incorrect email or password" message for unknown emails and wrong passwords | `apps/accounts/forms.py::LoginForm` |
| Logout is POST-only | Django 5 `LogoutView` (tested) |
| Deactivated members cannot log in; members are deactivated, not deleted | `User.is_active` |
| Session cookie: HttpOnly, SameSite=Lax, Secure + `__Host-` prefix in production | `config/settings/base.py`, `prod.py` |
| Open redirects after login are blocked | Django `url_has_allowed_host_and_scheme` (tested) |
| The language switch is POST + CSRF, only accepts `en`/`ar`, and never redirects to another website | `apps/core/views.py::set_language` (tested) |

## Authorization (roles and teams)
| Protection | Where |
|---|---|
| Every page except login/reset requires login | `LoginRequiredMixin` / `@login_required` (tested for every URL) |
| All access rules in one small file per app | `apps/*/permissions.py` |
| Tasks are always loaded through `visible_tasks(user)`; other teams' tasks return 404 (no IDOR) | `apps/tasks/views.py::get_visible_task_or_404` (tested) |
| Leaders can only create tasks in their own team, and every assigned volunteer must belong to that team | `TaskForm.clean()` (tested with forged POST data) |
| Leaders cannot set roles or teams, edit other leaders, change login emails or edit other teams | `MemberForm`, `can_edit_member` (tested) |
| Nobody can change their own role, team or active flag; only superusers edit superusers | `MemberForm`, `can_edit_member` (tested) |
| Only leaders and organizers mark a task Done or reopen it; volunteers can only set To do / In progress / Blocked / Waiting for review on their own tasks, both in the follow-up form and the one-click buttons | `apps/tasks/permissions.py::allowed_statuses` (tested with forged POST data) |
| Notifications are always filtered by `recipient=request.user` | `apps/notifications/views.py` (tested) |
| A member's page only lists tasks the *viewer* may see | `MemberDetailView` (tested) |

## Input and output
| Protection | Where |
|---|---|
| CSRF token on every form; every state change is POST-only | Django `CsrfViewMiddleware`, `require_POST` (tested) |
| All output auto-escaped by Django templates; no `|safe` or `mark_safe` anywhere | `templates/`, `apps/*/templates/` (XSS test in `test_permissions.py`) |
| Only Django ORM queries, no raw SQL | — |
| Photo uploads: real JPEG/PNG/WebP only (bytes checked, not the extension), max 2 MB, pixel limit, re-encoded to JPEG (strips EXIF/GPS and hidden payloads), random file name | `apps/accounts/images.py` (tested: fake PNG, SVG, GIF, oversize) |
| Photos are not publicly reachable; served by a login-protected view, file name taken from the database | `apps/accounts/views.py::avatar` |
| Request body limit 5 MB | `DATA_UPLOAD_MAX_MEMORY_SIZE` |
| Django admin cannot upload photos (bypassing validation) | `readonly_fields` in `apps/accounts/admin.py` |

## HTTP headers (production)
* `Content-Security-Policy`: `default-src 'self'`, no inline scripts or styles (Bootstrap is served locally) - `apps/core/middleware.py`
* `Strict-Transport-Security` 1 year, HTTPS redirect, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy`,
  `Permissions-Policy` (camera, microphone, location off)
* `Cache-Control: private, no-store` on pages for logged-in members
* `python manage.py check --deploy` passes with production settings (tested).
  HSTS preload is off on purpose until the domain owner decides to commit to it.

## Secrets and configuration
* Secrets only come from environment variables; `.env` is git-ignored; there is no default `SECRET_KEY`.
* `DEBUG` is off in base and production settings; the demo-data command refuses to run without DEBUG.
* The Django admin URL is configurable (`DJANGO_ADMIN_URL`).

## Known limitations / next steps
* Password-reset emails are not rate limited per address (Django default). If abused, add a throttle like `throttling.py`.
* The sign-up rate limit counts by `REMOTE_ADDR`. Behind nginx every request comes from 127.0.0.1, so all sign-ups share one limit (safe, but strict). If that becomes a problem, have nginx set the real client IP (`real_ip` module) instead of trusting `X-Forwarded-For` in the app.
* No two-factor authentication yet (could be added with `django-otp` for organizers).
* Dependencies should be updated regularly: `pip list --outdated`, and `pip-audit` before each release.
