# TEDx Baghdad volunteer task tracker

A small web app for the TEDx Baghdad organizing team: about 10 teams, 10 team
leaders and 100 volunteers. Leaders give tasks with a timeline, volunteers post
follow-ups, and everyone gets reminders before deadlines.

**Stack:** Django 5.2, PostgreSQL, Bootstrap 5 (served locally), Django templates.
No paid services: notifications are in-app plus email over any free SMTP account.

---

## What it does

| Who | Can do |
|---|---|
| **Organizer** | Everything: all teams, all members, all tasks. Creates teams, adds leaders. |
| **Team leader** | Adds volunteers to *their own* team, edits them, creates / edits / deletes their team's tasks, assigns one or more volunteers to each task, follows up on any task in their team, and is the only one (with organizers) who **marks tasks Done or reopens them**. |
| **Volunteer** | Sees the member directory and their team's tasks, posts follow-ups on tasks they are assigned to, moves them between To do / In progress / Blocked, and **sends them for review** when finished. Edits their own profile. |

### Task actions in detail

| Action | Organizer | Team leader (own team) | Assigned volunteer | Other volunteer in team |
|---|:-:|:-:|:-:|:-:|
| See the team's tasks | ✓ | ✓ | ✓ | ✓ |
| Create, edit, delete a task; change deadline or volunteers | ✓ | ✓ | – | – |
| Post a follow-up | ✓ | ✓ | ✓ | – |
| Set To do / In progress / Blocked | ✓ | ✓ | ✓ | – |
| Send for review ("I finished") | ✓ | ✓ | ✓ | – |
| Mark as Done (approve) | ✓ | ✓ | – | – |
| Reopen a Done task / send back from review | ✓ | ✓ | – | – |

The rules live in `apps/tasks/permissions.py` (`allowed_statuses`). Tasks waiting for review get no deadline reminders; leaders see them under "Waiting for your review" on the dashboard.

* **Member profile:** photo, name, email, phone, team, role.
* **Tasks:** title, description, team, one or more assigned volunteers, priority, start date, deadline, status
  (To do / In progress / Blocked / Waiting for review / Done).
* **Follow-ups:** a timeline of progress notes on each task, each one can also change the status.
* **Notifications:** the "Notifications" link in the top bar plus email, when
  a task is assigned or changed, when someone posts a follow-up, 24 hours before a
  deadline, and when a task becomes overdue (the leader is told too).
  Members can turn email off on their profile page.
* **Accounts:** two ways in.
  1. An organizer or leader adds a member, and the member gets an email with a link to choose their password.
  2. A new volunteer clicks **Create an account** on the login page, fills in their details (photo optional) and picks a team.
     The account stays switched off until a leader of that team (or an organizer) approves it on the
     **Sign-ups** page (the top bar shows how many are waiting). Approving lets them log in; rejecting
     deletes the request. Either way they get an email. Code: `apps/accounts/signup.py`.
* **Languages:** English and Arabic. The button in the top bar (and under the login box) switches
  language; Arabic pages are right-to-left. The choice is remembered in a cookie and on the member's
  profile, so emails and notifications reach each person in their own language.

---

## Where things live

```
tedx-system/
├── config/                 Project wiring, no business logic
│   ├── settings/
│   │   ├── base.py         Shared settings (reads environment variables)
│   │   ├── dev.py          Local development
│   │   ├── test.py         Used automatically by `manage.py test`
│   │   └── prod.py         Production: HTTPS, secure cookies, HSTS
│   └── urls.py             Maps URL prefixes to each app
├── apps/
│   ├── core/               Dashboard, security headers, shared form styling, demo data
│   ├── accounts/           Members: login, profile, directory, photos, invitations
│   ├── teams/              Teams + the "who manages which team" rule
│   ├── tasks/              Tasks, follow-ups, deadline reminders
│   └── notifications/      In-app notifications + sending emails
├── templates/              Site-wide layout, navbar, error pages, form partials
├── static/css/tedx.css     The TEDx red/black/white theme (all colours are here)
└── static/vendor/bootstrap Bootstrap 5.3.3, served from our own server
```

Every app follows the same layout, so once you know one you know them all:

| File | What goes there |
|---|---|
| `models.py` | Database tables |
| `permissions.py` | **Who may do what.** Every access rule is a small function here |
| `forms.py` | Input validation |
| `services.py` | Actions with side effects (save + notify + email) |
| `views.py` | Thin: load data, check permission, call a service, render |
| `urls.py` | The app's URLs |
| `templates/<app>/` | The app's HTML pages |
| `tests/` | Tests for that app |

### "Something is wrong with X, where do I look?"

| Problem | Start here |
|---|---|
| Someone sees or can edit something they shouldn't | `apps/*/permissions.py` (tasks: `visible_tasks`, teams: `can_manage_team`, members: `can_edit_member`) |
| Reminder emails not arriving / arriving twice | `apps/tasks/reminders.py`, then your cron job and the `EMAIL_*` variables |
| Who gets notified about what | `apps/tasks/services.py` (task events) and `apps/notifications/services.py` (sending) |
| Photo upload rejected or broken | `apps/accounts/images.py` |
| Login lockout too strict / too loose | `LOGIN_MAX_FAILURES`, `LOGIN_LOCKOUT_SECONDS` in `config/settings/base.py`, logic in `apps/accounts/throttling.py` |
| Colours, spacing, look | `static/css/tedx.css` |
| Navbar / page layout | `templates/base.html`, `templates/includes/navbar.html` |
| Task form fields or validation | `apps/tasks/forms.py` and `Task.clean()` in `apps/tasks/models.py` |
| Dashboard numbers | `apps/core/views.py` |
| Dashboard look | `apps/core/templates/core/` (`dashboard.html`, `_stats.html`, `_task_panel.html`, `_task_row.html`, `_team_overview.html`) and the "Dashboard" part of `static/css/tedx.css` |
| A word is wrong or still English in Arabic | `locale/ar/LC_MESSAGES/django.po` (see "Translations") |
| Sign-up requests / approvals | `apps/accounts/signup.py` |
| Arabic layout looks wrong (right-to-left) | `templates/base.html` (`dir`), `static/css/tedx.css` |

---

## Run it on your computer

Requirements: Python 3.12+ and PostgreSQL 14+.

```bash
# 1. Create a database
sudo -u postgres psql -c "CREATE USER tedx WITH PASSWORD 'tedx' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE tedx OWNER tedx;"

# 2. Install
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

# 3. Configure
cp .env.example .env                 # then set DJANGO_SECRET_KEY (command is in the file)

# 4. Create the tables and your own organizer account
python manage.py migrate
python manage.py createsuperuser

# 5. (Optional) fill the database with 10 demo teams and 111 demo members
python manage.py seed_demo           # only works in development

python manage.py runserver
```

Open http://localhost:8000. In development, emails are printed in the terminal
instead of being sent. To try reminders, run `python manage.py send_deadline_reminders`.

## Translations

Every text in the code is wrapped for translation: `{% translate "..." %}` in templates and
`_("...")` in Python. The Arabic texts live in one file, `locale/ar/LC_MESSAGES/django.po`.

```bash
sudo apt install gettext                     # once (Linux); needed by the two commands below
# After adding or changing texts, collect them into the .po file:
python manage.py makemessages -l ar --ignore=".venv/*" --ignore="staticfiles/*"
# Fill in the new msgstr "" lines in the .po file, then build the .mo file the app reads:
python manage.py compilemessages --ignore=".venv/*"
```

Commit both the `.po` and the `.mo` file. Restart `runserver` to see changes. A missing
translation just shows the English text.

## Tests and code checks

```bash
python manage.py test        # about 120 tests, uses PostgreSQL and the test settings
ruff check .                 # lint (style, bugs, common security mistakes)
ruff format --check .        # formatting
```

The tests cover the security rules directly: members can't open other teams'
tasks by changing the id in the URL, leaders can't promote people or touch
other teams, forged form fields are ignored, uploads are validated, CSRF is
enforced, login lockout works, and `check --deploy` passes for production settings.
`.github/workflows/ci.yml` runs all of this on every push once the code is on GitHub.

---

## Deploying

1. **Server:** any Linux VPS (or a free tier host) with Python and PostgreSQL.
2. **Environment variables:** everything in `.env.example`. In production also set
   `DJANGO_SETTINGS_MODULE=config.settings.prod`, a long random `DJANGO_SECRET_KEY`,
   `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, a hard-to-guess
   `DJANGO_ADMIN_URL`, `SITE_URL`, `MEDIA_ROOT` (a folder outside the code) and the `EMAIL_*` values.
3. **Setup:**
   ```bash
   python manage.py migrate
   python manage.py createcachetable      # login lockout uses the database cache
   python manage.py collectstatic --noinput
   python manage.py check --deploy        # must print no issues
   python manage.py createsuperuser
   ```
4. **Run:** `gunicorn config.wsgi --workers 3 --bind 127.0.0.1:8000` behind nginx (or Caddy)
   with HTTPS (Let's Encrypt is free). The proxy must send `X-Forwarded-Proto`.
   Do **not** expose `MEDIA_ROOT` through nginx: photos are served by the app to
   logged-in members only. Static files are served by WhiteNoise.
5. **Reminders:** add a cron job (free, nothing else to install):
   ```
   */15 * * * * cd /srv/tedx-system && .venv/bin/python manage.py send_deadline_reminders >> /var/log/tedx-reminders.log 2>&1
   ```

### Free email (SMTP)

* **Gmail:** turn on 2-step verification, create an *App password*, then
  `EMAIL_HOST=smtp.gmail.com`, `EMAIL_PORT=587`, `EMAIL_HOST_USER=<address>`,
  `EMAIL_HOST_PASSWORD=<app password>`. Limit is about 500 emails a day, which is
  plenty for 110 people.
* **Brevo** free tier (300 emails/day): `EMAIL_HOST=smtp-relay.brevo.com`.

---

## Security summary

See [SECURITY.md](SECURITY.md) for the full list prepared for the organizers' review.
In short: role and team checks on every view (with tests), 404 for objects outside
your scope (no IDOR), CSRF on every form, POST-only for every change, strict
Content-Security-Policy with no inline scripts, uploaded photos re-encoded and served
only to logged-in members, login lockout, secrets only in environment variables,
HTTPS/HSTS/secure cookies in production.

## Assumptions in this first version

These were decided without asking; each is easy to change:

1. **Volunteers can see all tasks of their own team** (read only), not other teams'.
2. **Team leaders can add volunteers** to their own team (not only organizers), and approve sign-up requests for their own team.
3. **Everyone logged in sees the member directory** with emails and phones,
   following the "everyone has an overview" note in the plan.
4. **"Due soon" means 24 hours** before the deadline (`REMINDER_DUE_SOON_HOURS`).
5. **English and Arabic interface**, Baghdad time zone.
6. **Telegram notifications** are not included yet; `apps/notifications/services.py`
   is the single place to add another channel.
