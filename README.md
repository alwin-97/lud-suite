# Let Us Dream Admin Platform

The platform provides a shared login and application launcher. Features include

- username or email and password sign-in for administrators and authorized platform users;
- Google authentication for all pre-authorized platform users;
- a protected administrator dashboard and configuration portal;
- reusable locations, chapters, and cohorts with a configurable default length;
- cohort terms with multi-format materials (documents, images, and external URLs);
- shared images, videos and files at location, chapter and cohort levels;
- resource upload/view drawers with role-based access, parent-level sharing, and audit history;
- cohort-level Community Leader, Mentor, and Mentee role assignments;
- participant workspace displaying active cohort terms, syllabus documents, and learning resources;
- support for assigning multiple roles and cohorts to one user;
- Django's built-in administration site for managing administrator accounts and
  Google OAuth configuration.

## Record retention

DREAMS and platform records use `is_active` for deactivation. Deactivating a parent
pauses access through that parent and preserves the status of each child.
Restoring the parent therefore keeps individually disabled records inactive.
Use the status control or edit form to reactivate a record. Django admin also
shows inactive reports, term resources, activities and submissions.

For application code, use `deactivate()` on a record or queryset. The ORM
`delete()` methods on these business models also deactivate. Audit history and
global settings reject deletion. For models based on `ActiveRecord`, use
`.active` for live data and `.objects` for all records. Joined counts need
explicit status filters. Application grants use `app.grant(user)` and
`user.app_grants.filter(application=app).deactivate()` to retain the mapping.

## Local setup

Shared resources uploaded at location, chapter and cohort levels are
stored in `PRIVATE_RESOURCE_ROOT` (`private_resources/` by default). They are
downloaded through authenticated views, including video range requests. Keep
this directory outside public media/static hosting. Active members can read
resources in their groups and their parent levels; uploads and removal require
the relevant resource permission in a role assigned directly at that level.
Each uploaded file may be up to 100 MB (`RESOURCE_UPLOAD_MAX_BYTES`).

Create and activate a virtual environment, then install the dependencies:

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Prepare the database and create the first administrator:

```bash
python manage.py migrate
python manage.py createsuperuser
```

Start the development server:

```bash
python manage.py runserver
```

Sign in at `/` to open the application launcher at `/home/`. Platform administrators
manage accounts and grants at `/platform/users/` and applications at
`/platform/applications/`. External destinations open in a new tab and manage
their own authentication. Register each installed internal app using its own
top-level route, such as `/events/`. Registration does not install application code.

DREAMS opens at `/dreams/` with administration at `/dreams/dashboard/` and the
member workspace at `/dreams/workspace/`. Use `/dreams/configuration/` to manage
locations, chapters, cohorts and terms. Django administration remains at
`/django-admin/`.

To seed an empty development installation, run the following after migration.
Save the generated credentials outside the repository.

```bash
(umask 077 && python manage.py seed_demo > "$HOME/lud-demo-logins.txt")
```

For deployed environments, set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, and
`DJANGO_ALLOWED_HOSTS` (a comma-separated host list). The defaults are intended
for local development only.

## Authentication

Administrators can set a username and password in **Users → Add user** or
**Edit access**. The username defaults to the email address. Leaving both password
fields blank keeps an existing password unchanged. New users without a password
can sign in with Google once the provider is configured in Django administration.

Both methods require an active platform account. Public signup is disabled.
Platform administrators can enter any enabled application. Other users need
an explicit grant for restricted apps. DREAMS administrators can create shared
accounts in `/dreams/users/`, which automatically grants DREAMS access.
They manage education details and assignments locally. Changing credentials
or granting access to other apps requires platform administration.

## Tests

```bash
python manage.py test
```
