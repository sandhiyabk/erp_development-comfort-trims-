# Comfort Auto Trims — Material Master Workbench

A small ERP web application for creating, reviewing and approving Material Master
records. Built with Django 5.x, HTMX and SQLite/PostgreSQL.

## Roles

| Role      | What they can do                                                        |
|-----------|-------------------------------------------------------------------------|
| CREATOR   | Create/edit/delete drafts, submit for approval, edit + resubmit rejected |
| APPROVER  | Review pending materials, approve or reject (rejection needs a reason)   |

### Material statuses

`DRAFT → PENDING → ACTIVE`, with `REJECTED` (→ resubmit back to `PENDING`).

## Requirements

- Python 3.11+
- Django 5.2+ (see `requirements.txt`)

```bash
python -m pip install -r requirements.txt
```

## Setup

### Option A — SQLite (recommended for local development)

1. Configure environment:

   ```bash
   copy .env.example .env
   ```

   Leave `DATABASE_URL` empty so SQLite is used automatically.

2. Apply migrations and seed demo data:

   ```bash
   python manage.py migrate
   python manage.py seed_demo_data
   ```

3. Start the server:

   ```bash
   python manage.py runserver
   ```

   Open http://localhost:8000 and log in with one of the demo accounts
   (password is `coat@123` for all):

   - `priya` — Creator
   - `rekha` — Creator
   - `arun` — Approver

### Option B — PostgreSQL (production-style)

1. Create a database and role, e.g.:

   ```sql
   CREATE ROLE erp_user LOGIN PASSWORD 'erp_password';
   CREATE DATABASE erp_db OWNER erp_user;
   ```

2. Configure environment:

   ```bash
   copy .env.example .env
   ```

   In `.env` set:

   ```ini
   DJANGO_ENV=prod
   SECRET_KEY=a-long-random-secret
   ALLOWED_HOSTS=localhost,127.0.0.1
   DATABASE_URL=postgres://erp_user:erp_password@localhost:5432/erp_db
   ```

3. Apply migrations and seed demo data:

   ```bash
   python manage.py migrate
   python manage.py seed_demo_data
   ```

4. Run with a WSGI server:

   ```bash
   python -m pip install gunicorn   # *nix only
   gunicorn config.wsgi:application
   ```

   Or locally: `python manage.py runserver`

## Running the tests

```bash
python manage.py test
```

The suite covers the state machine, permission enforcement (role/owner/status
403s), and all form validation rules.

## Project structure

```
config/       Settings (dev/prod split via DJANGO_ENV), URL routing
accounts/     Profile model with CREATOR/APPROVER roles
materials/    Material, ApprovalAction, ActivityLog models; services.py
              (state machine); MaterialForm; list/detail/form views
approvals/    Approver queue + approve/reject HTMX actions
activity/     Reports (full page + HTMX drawer) from ActivityLog
dashboard/    Home with status cards and action tiles
templates/    Base layout, login, shared partials
static/       base.css, app.js, vendored htmx.min.js
```

## Notes

- **HTMX only** powers dynamic behavior (inline field validation on blur,
  tab switching, drawer, approval-row removal). A tiny bit of vanilla JS is
  used purely for UI toggles.
- Every state change writes one `ActivityLog` row — that log is the single
  source of truth for the Reports view.
- Approval routing picks the approver with the fewest pending materials.
- Material numbers are generated as `R` + 9 random digits.
