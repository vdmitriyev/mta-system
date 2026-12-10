=======
History
=======

2.9.3 (2026-12-10)
-------------------

* E-mails: added the missing templates of the login alert and the project e-mails (``.gitignore`` ignored them).

2.9.2 (2026-12-10)
-------------------

* Notifications have their own page **Notifications**, opened with the new bell icon in the header. The bell shows the number of unread ones; the gear (page **Account**) has no notifications any more.

2.9.1 (2026-12-09)
-------------------

* ``users.email`` is unique. The migration marks newer users with the e-mail of an older one as deleted.
* Registration: the captcha is checked before the course code, and 10 wrong tries in 15 minutes block the address.
* OpenRefine: a container that does not start no longer gets a login, and the account stays "not created".
* The app runs as the user ``mtas`` (not root) and reaches Docker through a socket proxy that only the app can reach. **Run** ``task prod:up``: it gives the folders of the app to this user.
* Test copy: own image names for sqlmate and SurveyLite, so it no longer replaces the images of production.

2.9.0 (2026-12-09)
-------------------

* Login: failed logins are counted per account, from all addresses together (10 in 15 minutes, 30 in 24 hours). nginx passes only the real client address and limits ``/login`` and ``/register``: run ``task prod:nginx-recreate``.
* Each login attempt to an admin account sends an e-mail to this admin.
* Admins get a PIN of 12 digits. ``task prod:create-admins`` gives existing admins with a shorter PIN a new one.
* Production does not start with the sample secrets (``change-me-…``), a ``SECRET_KEY`` shorter than 32 characters, the PostgreSQL password ``postgres`` or the course code ``CODE``. **Check** ``envs/.env`` **before the update.**
* ``task app:init-env`` writes random secrets into new env files.
* Registration: the new unique column ``users.account_number`` stops two registrations from getting the same number.

2.8.5 (2026-12-08)
-------------------

* Admin page **Admin actions**: all entries can now be seen, 100 per page, newest first. The links **Previous** (newer) and **Next** (older) and the text "Page 2 of 5 · entries 101–200" are above and below the table. The filter searches the current page only.
* Admin page **Projects** → a project → **Applicants**: the new first column **ID** shows the user ID, as on the page **Users**.

2.8.4 (2026-12-06)
-------------------

* Page **Projects**: each project has the new headers **Overview** (progress and deadlines) and **Application** (the form to apply, or the status of the application), in the same style as **Milestones**.
* Page **Projects**: the progress has 4 steps: **Apply**, **Get a task**, **Solve the tasks**, **Submit report and repository link**.
* Page **Projects**: the field **Note (optional)** is now **Application note (optional)** and is 2 lines high.

2.8.3 (2026-12-06)
-------------------

* Page **Submissions**: the file tables of all exercises have the same column widths, so the columns **Size**, **Uploaded** and the button **Delete** line up from one exercise to the next.
* Page **Submissions**: the deadline shows how much time is left, for example "3 days left", as on the page **Projects**. After the deadline it shows "passed".

2.8.2 (2026-12-04)
-------------------

* Main menu: icons (Bootstrap Icons 1.13.2, MIT license), served by the app from `app/static/bootstrap-icons/`.

2.8.1 (2026-12-04)
-------------------

* New automatic notifications: "New page: Projects" and "New project: <title>" (new event `project`; add it to `NOTIFICATIONS_AUTO` if you set this setting).
* Page **Account**: notifications are separate boxes; new ones have a green bar.

2.8.0 (2026-12-03)
-------------------

* New page **Projects**. Students apply for a project until the application deadline, see how the project is organised and its milestones, open their assigned task (PDF) and enter the link to their GitHub or GitLab repository (`github.com`, `gitlab.com`, `gitlab.<domain>`) until the submission deadline.
* New admin page **Projects**: a pool of PDF tasks per project, assigning a task to one or more applicants, withdrawing a task with a required comment, adding late applicants and a CSV export.
* The e-mail with the task has its own page, as the notifications: edit the text, send a test, then send each student an own e-mail with the PDF attached.
* Admin menu: **Exercises**, **Submissions**, **Reviews** and **Bonus points** are now in the drop-down menu **Exercises**.
* Switch the page on at **Visibility** → **Menu: Projects**.
* New setting `STUDENT_PROJECTS_DIR` (default `student_projects/`), mapped in `compose.prod.yaml` and packed by `task prod:backup`.
* Update: `task prod:app-recreate` (creates `student_projects/`), then `task prod:migrate` (new tables `projects` and `project_*`).

2.7.8 (2026-11-30)
-------------------

* Pages **Services** and **Submissions** load faster: they read the survey status of a user from SurveyLite at most once a minute (new setting `SURVEYLITE_REFRESH_SEC`, default `60`) and wait at most 3 seconds for SurveyLite. Between two reads, the pages show the status saved in the app. If SurveyLite does not answer, the pages are slow at most once in this time.
* A service or an exercise that waits for a survey has the new button **I completed the survey – check again**. It reads the status from SurveyLite at once.
* An upload that waits for a survey reads the status again before it is refused, so an upload right after the survey works.
* Database: new column `surveylite_service.status_read_at` (migration `e8b4c2f7a1d6`).

2.7.7 (2026-11-30)
-------------------

* Page **Services** and the admin pages load faster: the app reads the state of all containers with one request to Docker. Before, it asked Docker once more for each container on the server.

2.7.6 (2026-11-30)
-------------------

* Page **Services**: each service has a link icon next to its name. A click on it copies the link to this service, for example `/services#service-postgresql`. Someone who opens the link goes straight to the service, and the page shows it with a blue outline.
* Page **Services**: the top row of each service, with its name, has a darker background.

2.7.5 (2026-11-29)
-------------------

* SurveyLite: new setting `SURVEYLITE_PARTICIPANT_LABEL` (optional, off by default). The app gives this label to each new participant in SurveyLite, for example `mtas-course-name`. All users get the same label, so it does not point to a user. 

2.7.4 (2026-11-27)
-------------------

* SurveyLite: the survey for uploads is now set for each exercise, not for all uploads. The table **Uploads that need a survey** has one row for each exercise with submissions (also hidden ones).
* Page **Submissions** (users): only the exercise that waits for a survey shows the survey link instead of the upload form. The other exercises stay open.
* The rules are stored in the table `service_requirements` with the key `submission:<id of the exercise>`. A rule with the key `submissions` (2.7.3) has no effect any more: set the survey again for each exercise.
* Admin log: the action is now called "Survey needed for a service or an upload".
* E-mails: new setting `MAIL_SIGNATURE`, the last line of the registration and notification e-mails. Default: `Course Team`.

2.7.3 (2026-11-27)
-------------------

* SurveyLite: the upload of submissions can wait for a completed survey. The admin page **SurveyLite** has a new table **Uploads that need a survey**; the services have their own table **Services that need a survey**.
* Page **Submissions** (users): until the survey is completed, it shows the survey link instead of the upload form. The users still see their files and deadlines. The app also refuses an upload sent directly.
* The rule is stored in the table `service_requirements` with the key `submissions`: no database migration.
* Test copy: new check `survey-gate-upload` in `tests/testenv/services_check.py`.

2.7.2 (2026-11-23)
-------------------

* Fix: server error on the admin page **Notifications** for databases that ran an earlier version of the notifications migration.

2.7.1 (2026-11-23)
-------------------

* Registration works when PostgreSQL or another service is not reachable: the user is created and gets the e-mail; the status page names the services that are not ready yet.

2.7.0 (2026-11-22)
-------------------

* Notifications (issue #6) on the page **Account**, unread count on the gear icon. New users see only newer ones.
* Page **Account**: heading "User" on the e-mail card.
* Admin page **Notifications**: write, show, hide, edit, delete; read counts; panel **Notification rules**.
* E-mails only by an admin: optional test, then to who did not get it yet, all, or chosen users. Editable subject. Page **E-mail history**.
* Automatic notifications wait until an admin shows them. Setting `NOTIFICATIONS_AUTO`; **Visibility** can switch notifications off.
* Markdown in notifications, e-mails and descriptions.
* E-mail texts are Jinja2 templates in `app/templates/emails`.
* Less DEBUG logging from the Markdown package.
* README: section "Web UI" with screenshots.
* Database: tables `notifications`, `notification_reads`, `notification_emails`, `email_batches`, `email_batch_items`.

2.6.7 (2026-11-22)
-------------------

* Cron jobs: the new service `cronjobs-ofelia` (`compose.prod.yaml`, jobs in `provision/ofelia/config.ini`) runs commands of the app at fixed times. Tasks `prod:start-cronjobs` and `prod:restart-cronjobs`.
* Each night, the running Metabase and OpenRefine containers of the users are stopped (command `stop-containers`, code in `app/cronjobs.py`): frees RAM and CPU. The **Admin log** notes each stopped container ("Container stopped (night)"). The users start them again with **Start service**; the page **Services** says so. New setting `NIGHT_STOP_SERVICES` (default `metabase;openrefine`); by hand: `task prod:stop-containers`.

2.6.6 (2026-11-22)
-------------------

* **Services creation**: new column **Display order**, the position of the service on the page **Services** of the users (from `SERVICES_UI`). Services that are not in `SERVICES_UI` show "not shown".
* **Services** (users): the button "Start service" has the same style as the import buttons of PostgreSQL (blue). While the service runs, it stays grey.

2.6.5 (2026-11-22)
-------------------

* Metabase `v0.57.3` → `v0.64-lts` (`METABASE_VERSION`). New users get the new version; existing containers keep their version.
* Metabase runs on its default port `3000` in the container. The app reaches it by the container name (`http://metabase-3001:3000`), nginx too. `METABASE_BASE_URL` is now only for an app outside Docker (e.g. `http://localhost`). Existing Metabase containers (port `80`) need **Create again**; nginx needs `task prod:nginx-recreate`.
* **Admin log**: the entries for created services show the images with their versions.
* Containers of the users (Metabase, OpenRefine, WordPress): if the Docker network `DOCKER_NETWORK_NAME` is missing, the app stops with a clear message. Before, the container was created but never started. A container that cannot start is removed again.
* `DOCKER_NETWORK_NAME` not set: the default network of Docker (before: `mtas-network`, which no compose file creates). Enough for `task app:serve`. `compose.yml` sets it for the dev setup.
* **Services** (users): the part "Start service" shows the text first, then the button, as the dataset import of PostgreSQL. While the container runs, the button is grey and cannot be clicked. Below it: **Status: Running** in green (red when stopped). The page updates both every 15 seconds.
* Dev setup (`task dev:up`): nginx listens on `127.0.0.1:5180` (HTTP) and `127.0.0.1:51443` (HTTPS) instead of `80` and `443`. nginx redirects HTTP to the port `HTTPS_PORT`.
* New setting `HTTPS_PORT` (default `443`): the links of the app to nginx use this port, e.g. `https://localhost:51443/metabase/3001/`. `compose.yml` sets `51443`; `compose.prod.yaml` passes `HTTPS_PORT` of `.env` to the app and to nginx.
* WordPress: new sites get the address `https://<SERVER_FQDN>[:HTTPS_PORT]/wordpress/<port>/` (before: `http://`, without the port). Existing sites keep their address.

2.6.4 (2026-11-22)
-------------------

* Removed the old names kept for backward compatibility: the admin addresses `/mtas-admin/configs`, `/mtas-admin/service-accounts` and `/mtas-admin/basic-auth-check`, the variable `FLASK_SECRET_KEY` (use `SECRET_KEY`) and the task `prod:reload` (use `prod:nginx-reload`).

2.6.3 (2026-11-20)
-------------------

* **Reviews**: an exercise with submissions shows **submitted** while the user has files for it, and **not submitted** when all files are deleted (also the second dot on the admin page).

2.6.2 (2026-11-20)
-------------------

* Times are stored in UTC and shown in the local time of the server (`TZ`), also on **Admin log**, **Logins** and **Users**. Deadlines are entered in local time.
* **Admin log** also lists accounts and containers of the services (created, started, stopped, passwords, logins) and surveys.
* Temporary files of stopped uploads (older than 1 hour) are deleted when the app starts.
* Code: reviews and bonus points in `app/routers/admin_grading.py`; one upload limit and one file download helper (`app/web.py`).
* Database: new migration: deadlines, deleted files and task times from local time to UTC.

2.6.1 (2026-11-20)
-------------------

* **Downloads** (users): no file name and no points under the entries; only the title, the description and the exercise.
* **Admin log**: shows the user ID of the admin instead of the e-mail.
* **Reviews** (admin): the legend of the four dots is below the table, on the right.
* Database: new migration: `admin_actions.admin_email` → `admin_id` (existing entries get the ID of the admin, if found).

2.6.0 (2026-11-20)
-------------------

* New admin page **Downloads**: files (PDF, ZIP, MD, TXT, SQL; max. 50 MB) in a set order, optionally linked to a bonus exercise. Users see them on **Downloads** once the admin switches it on at **Visibility**. Folder: `data/downloads/`.
* New admin page **Admin log**: who changed reviews, bonus points, deadlines, files, exercises, downloads and settings.
* **Edit review**: **Previous** and **Next** buttons.
* **Reviews**: cells with files that are not reviewed show **to review**; filter **Only users to review**.
* Submissions: files with the same content as another user's file are marked **same file**.
* `task prod:backup` also packs `data/downloads/` and keeps the newest 14 backups of each kind (`BACKUP_KEEP`, `--keep`).
* Database: new tables `downloads` and `admin_actions` (migration runs on start).

2.5.4 (2026-11-20)
-------------------

* **Edit review**: two equal columns; the submitted files are on the left, **Preview of the review (HTML)** on the right.
* **Edit review**: **The solution was submitted** is ticked only if the user uploaded files.
* Bonus points must be between 0 and the maximum of the exercise.
* `task prod:backup` also packs `submissions/` (`-- --no-files`: only the database).
* `import-data-exercises --update` (`task prod:import-exercises -- --update`) also changes existing exercises.
* **Submissions**: size of the files and free disk space; **ZIP** buttons in a row at the bottom.
* Submitted PDFs open in a new tab; each file has a **Download** button.
* Submission page: **Previous** and **Next** buttons, and the file path in its own column.
* Admin tables show the e-mail in its own column.
* Services are in one order in the admin UI: PostgreSQL, pgAdmin 4, sqlmate, Metabase, OpenRefine, MariaDB, WordPress, SurveyLite.

2.5.3 (2026-11-20)
-------------------

* Admin page of a submission: the list of files has the full width, the personal deadline is below it. PDF files have a **Preview** button and are shown in the page (the first PDF at once), with a link to open them in a new tab.
* Admin page **Edit review**: new panel **Bonus points** (for exercises with a bonus part). The admin saves the review and the bonus points on one page.
* Bonus points: a cell without saved points shows `–` (before: `0.0`). Saved points are green, on the admin page and on the page of the user.

2.5.2 (2026-11-20)
-------------------

* Admin: new date picker for deadlines. Weeks start on Monday, time in 24 hours, button **23:59**. Deadlines are entered as `DD.MM.YYYY HH:MM`, e.g. `30.11.2026 23:59`; only a date means 23:59 of that day.
* All pages and the confirmation e-mail show date and time in European format: `30.11.2026 23:59`. The CSV file of the exercises keeps the ISO format (`2026-11-30T23:59:00`).
* Page **Services**: the sample dataset buttons are now below the text, larger and blue.
* Page **Submissions**: the table column **File** is now **Upload**.
* Pages **Submissions** and **Reviews**: the header of each exercise has a grey background, so it stands apart from the open panel below it.

2.5.1 (2026-11-20)
-------------------

* Admin page **Exercises**: new button **Download CSV**. It gives all exercises (also the hidden ones) in the format of `setup/initial_exercises.csv`: a backup, and the file for a new deployment.
* New command `python -m app.cli export-data-exercises` and task `task prod:export-exercises`: write the same file to `.backups/<date>-<time>-initial_exercises.csv` (or to `--file`).

2.5.0 (2026-11-20)
-------------------

* New: students submit their solutions as PDF, TXT, MD or DOCX files on the page **Submissions**. They can upload and delete files until the deadline of the exercise. The app checks the type and the content of each file. One upload has at most 10 MB; a user has at most 5 files per exercise (`SUBMISSION_MAX_FILES`).
* The files are in the folder `submissions/` (`SUBMISSIONS_DIR`): `<user-id>_<name>/<EXERCISE_CODE>/<file>`. `compose.prod.yaml` maps it to `./submissions` on the host. Back up this folder: `task prod:backup` copies only the database.
* New admin page **Exercises**: add exercises and change them, also the deadline, the review, bonus and submission parts, and the confirmation e-mail.
* New admin page **Submissions**: files per user and exercise, download of one file or all files of an exercise (ZIP), deletes, and a personal deadline (extension) for a user.
* Optional confirmation e-mail after each upload and delete, switched on per exercise. It lists the files with size and SHA-256 hash.
* nginx: uploads to `/submissions/<code>/upload` are limited to 11 MB (10 MB of files plus the form). Rebuild nginx: `task prod:up`.
* Database: new migration (exercise columns `has_submission` and `submission_email`, tables `exercise_submissions` and `submission_extensions`). The app applies it on start; existing exercises have submissions switched off.
* **Breaking:** `setup/initial_exercises.csv` needs the new columns `has_submission` and `submission_email` (see `samples/initial_exercises.csv`). A file in the old format is not imported; the log says which columns are missing.

2.4.9 (2026-11-19)
-------------------

* sqlmate: the app creates the account with the registration e-mail and the internal e-mail of the user (`internal_email` of `POST /api/v1/users`). The login in sqlmate is now the registration e-mail, not the internal e-mail. Needs sqlmate 1.12.0 or newer.
* sqlmate: new version 1.12.0 (was 1.11.0). Build the image and replace the running sqlmate: `task sqlmate:rebuild`, then `task sqlmate:init`.
* Docs: `docs/development.md` and the README name the e-mails and the version of sqlmate.

2.4.8 (2026-11-18)
-------------------

* New tasks `task sqlmate:rebuild` and `task surveylite:rebuild`: build the image again from `temp/sqlmate` or `temp/surveylite` and replace the running container. The data stays. For sqlmate, the database container keeps running; if the new version changes the database, run `task sqlmate:init`.
* Taskfiles of sqlmate and SurveyLite: the checks before a start are separate tasks. `check-setup` checks the env file and the network of mta-system, `check-image` checks the image. `up` runs both, `rebuild` runs only `check-setup`.
* Admin menu: **Auto creation** is a menu entry of its own, no longer under **Services**.
* Docs: `docs/deployment.md` names the new `rebuild` tasks.

2.4.7 (2026-11-15)
-------------------

* SurveyLite: fixed the link **Log in to SurveyLite** and the survey links. When SurveyLite put the server name in front of `/surveylite` (`https://<host>/<host>/surveylite/me?auth=...`), the link did not work. The app now drops everything before `/surveylite/`. This also fixes the links that are already stored.

2.4.6 (2026-11-15)
-------------------

* Admin page **Visibility**: the services are in two columns, aligned as on **Settings** (one column on small screens). The deprecated services are folded under **Deprecated services**; a click unfolds them.

2.4.5 (2026-11-13)
-------------------

* Backup of the database: `task prod:backup` (server) and `task db:backup` (computer) copy the SQLite database to `.backups/`. The name starts with the date and time, for example `20261113-201500-mta-system.db`. The copy is complete also while the app runs. Git and the Docker image do not include `.backups/`.
* New command `create-admins` (`task prod:create-admins`, `task app:create-admins`, `task dev:create-admins`): creates an account for each e-mail in `SYSTEM_ADMINS`. It prints the user ID, the PIN and the login link, and sends the login data by e-mail. `--no-mail` only prints. Existing accounts stay.
* Log: outside production, the log shows only the e-mail of a new login link, no longer the full link.
* E-mails: the subject starts with `[MTA-SYSTEM]`. The sender name is "modular teaching assistance system". The registration e-mail ends with "Course Team" (was "VLBA Course Team").
* Admin overview, **Background tasks**: the column **Result** shows the user ID that the task is about. New column `about_user_id` in the table `background_tasks`.
* Login history: the new table `login_history` stores each login attempt with the user ID, the method (e-mail and PIN, or login link) and the result (success, failed, blocked). It stores no e-mail. The new admin page **Logins** (in the menu after **Monitoring**, template `admin/logins_history.html`) lists the newest 200 attempts, of all users or of one user.
* Docs: the README and `docs/deployment.md` describe admin accounts, backups and the login history. `docs/development.md` describes the new commands and how to get a login link without a mail server.

2.4.4 (2026-11-13)
-------------------

* pgAdmin 4: fixed 502 at `/pgadmin4/`. On servers where Docker uses `no-new-privileges`, pgAdmin 9.x listens on port `8080` instead of `80`. pgAdmin now always uses `8080`, and nginx connects to it there. To apply it, run `task prod:up`.
* New page **Account** (`/account`): shows the registration e-mail of the user and has a gear icon.
* Icons: the address of `icons.svg` now changes with the file, so browsers load new icons. Before, an old copy had no gear icon. The gear looks like the theme button.
* Test copy: pgAdmin 4 runs with `no-new-privileges`, as on such servers.
* nginx image: has `ping` (package `iputils-ping`), to check the connection to other containers.
* Docs: `docs/deployment.md` names the port of pgAdmin 4. 
* Docs: also explains that the `prod:` tasks use the env file in `ENV_FILE_NAME`. Without it, they use `envs/webapp-dev-local.env`, not `envs/.env`.

2.4.3 (2026-11-13)
-------------------

* pgAdmin 4: new version 9.19 (was 8.12). pgAdmin 9.x accepts the user name from nginx only from a trusted proxy. `provision/pgadmin4/config_local.py` now trusts the private networks of Docker. Without this, users see the login page of pgAdmin.
* pgAdmin 4: nginx and pgAdmin now share a secret. nginx sends it with each request. pgAdmin accepts the user name only with it. Before, every container in the network could log in to pgAdmin as any user.
* The secret is in the new file `envs/pgadmin4-proxy.env`. `task app:init-env` creates it from `samples/pgadmin4-proxy.env` with a random value. `task prod:up` and `task prod:nginx-recreate` stop if the file is missing. In development, the file is optional.
* To update a server: back up the volume `pga4volume-service`, then run `task app:init-env`, `task services:pull-pgadmin4` and `task prod:up`.
* `versions.env` is shorter. sqlmate and SurveyLite each have their own block. `SQLMATE_SOURCE` and `SURVEYLITE_SOURCE` are gone: the images must be on the server. 
    - `task services:build-sqlmate` and `task services:build-surveylite` build them from `temp/sqlmate` and `temp/surveylite`.
* nginx picks the HTTPS certificate by itself. On each start, nginx uses `certbot/conf/live/<SERVER_FQDN>/` if it exists, else the self-signed certificate. 
  - The `prod:` tasks read `SERVER_FQDN` from the env file of the app (`ENV_FILE_NAME`). 
`task prod:cert` needs no host name anymore: it gets the certificate for `SERVER_FQDN` and restarts nginx.
* Docs: the README, `docs/deployment.md` and `docs/development.md` are shorter and in plain language. `docs/deployment.md` has a new section **pgAdmin 4** and a table with the task that gets each image. All three link to this file.

2.4.2 (2026-11-13)
-------------------

* New task `prod:app-recreate`: builds the app again and recreates only the app. Then it reloads nginx, so nginx finds the new container.
* After `prod:app-recreate`, the app needs a few seconds to start. Until then, nginx answers with 502. You do not need `prod:migrate`: the app applies the migrations on each start.
* New tasks for development: `dev:app-recreate`, `dev:nginx-recreate` and `dev:nginx-reload`.
* Docs: the README and both guides list the new tasks.

2.4.1 (2026-11-13)
-------------------

* Admins can delete a user on the page **Users**. The user can no longer log in. The e-mail gets a prefix, for example `deleted-20261113-a1b2-sam@uni.example`, so the address can register again. The containers of the user stop. The databases and accounts stay. Admins cannot delete their own account.
* sqlmate has its own compose file `provision/sqlmate/compose.yml` and its own tasks (`sqlmate:up`, `sqlmate:init`, `sqlmate:logs`, ...). It uses the image `sqlmate:<SQLMATE_VERSION>` and keeps its data. `prod:sqlmate-init` is now `sqlmate:init`.
* SurveyLite has its own compose file `provision/surveylite/compose.yml` and its own tasks (`surveylite:up`, `surveylite:logs`, ...). It uses the image `surveylite:<SURVEYLITE_VERSION>` and keeps its data.
* Renamed `provision/wordpress/docker-compose.yml` to `provision/wordpress/compose.yml`.
* nginx: fixed `task prod:cert`. Port `80` answered all requests with 404, also the requests of Let's Encrypt. Now nginx serves `/.well-known/acme-challenge/` and redirects all other requests to HTTPS.
* New task `prod:nginx-recreate`: builds nginx again and recreates only nginx. `prod:reload` is now `prod:nginx-reload`. The old name still works.
* nginx: fixed pgAdmin 4 at `/pgadmin4/`. It answered with 502 after pgAdmin got a new address. nginx now looks up the address at each request.
* SurveyLite: the login link and the survey links now use `SURVEYLITE_URL`. Before, some links opened a page of mta-system instead of SurveyLite.
* Dataset import: if a file is missing, the user sees only its name, for example "file not found: tutorial_flights.zip". The path on the server stays hidden.
* `task --list` shows shorter descriptions.
* Docs: the README lists the main tasks. `docs/deployment.md` lists all `prod:` tasks and explains how to delete a user.

2.4.0 (2026-11-12)
-------------------

* New services **sqlmate** (SQL exercises) and **SurveyLite** (anonymous surveys) in `compose.services.yml`, built from their source folders (`SQLMATE_SOURCE`, `SURVEYLITE_SOURCE` in `versions.env`). The app creates the accounts through their APIs. The services page shows the login link, the login and the PIN of sqlmate, and the link to `/me`, the login, the PIN and the personal survey links of SurveyLite.
* SurveyLite participants are anonymous: only the new table `surveylite_service` of the app links a participant to a user.
* New admin pages **Services → sqlmate** and **Services → SurveyLite**: give surveys to the users, read their status, and choose services that open only after a completed survey.
* nginx: sqlmate at `/sqlmate/`, SurveyLite at `/surveylite/` (`SURVEYLITE_URL_PREFIX`). New task `prod:sqlmate-init`.
* sqlmate 1.9.0: the API key of the app is `API_KEY` in `envs/sqlmate-service.env` (same value as `SQLMATE_API_KEY` of the app); sqlmate stores it at start, so `flask api-create-key` is no longer needed. compose no longer mounts the `migrations` folder of the source, and sqlmate also starts without exercises.
* SurveyLite 0.21.0: the services page shows the personal login link of `/me` ("Log in to SurveyLite"), and the survey links also log the user in, so surveys with `require_login` open with one click. The admin page makes a new login link on request ("New login link"). Participants from before get their login link on the next visit of the services page. SurveyLite trusts the forwarded address of nginx (`FORWARDED_ALLOW_IPS`), so its login limits count per user address.
* The test copy also runs sqlmate, SurveyLite and the nginx of production, and checks them.
* sqlmate and SurveyLite are optional: Docker starts them only with their Compose profile (`COMPOSE_PROFILES=sqlmate,surveylite` in the file `.env` of the project folder). Without it, `task prod:up` and `task dev:up` need no source code of them. `services:update-all` builds them only if their profile is on, `prod:sqlmate-init` stops with a message if it is off, and `services:versions` shows `COMPOSE_PROFILES`.
* `task prod:up` and `task dev:up` no longer start the shared Metabase and OpenRefine containers (the app starts one of each for each user). They start only with the profiles `metabase` and `openrefine`. The OpenRefine image comes from `task services:build-openrefine`.
* `samples/webapp.env`: separate blocks for the settings of sqlmate and of SurveyLite.
* Production: PostgreSQL is reachable from outside (port `5432` on all interfaces, other port with `POSTGRESQL_PUBLIC_PORT`). PostgreSQL and pgAdmin 4 restart with the server (`restart: unless-stopped`). In development, PostgreSQL stays on `127.0.0.1`.
* The README is shorter: the setup, tests and API moved to `docs/development.md`, the Docker image, production and the versions of the services to `docs/deployment.md`. The README lists the supported versions of the services in a table.

2.3.0 (2026-11-11)
-------------------

* Deprecated JupyterHub, NiFi and Superset: the app creates no new accounts in them, also if they were switched on before. "Auto creation" and "Visibility" mark them, the command `auto-creation --on` refuses them.
* New settings `CONTAINER_NAME_PREFIX` (in front of the names of the containers and volumes of the users), `CONTAINER_PUBLISH_PORTS` (false: the containers are reached by their names only) and `WORDPRESS_DB_HOST` (MariaDB as the WordPress containers reach it).
* The test copy also runs pgAdmin 4, MariaDB and the containers of a user (Metabase, OpenRefine, WordPress), in two network variants, and checks each service.
* `task testenv:deploy` removes the test copy after the checks, also when a check fails (then it shows the logs first). `TESTENV_KEEP=true` keeps it running.
* Visibility: the columns key, description, status and action line up over all blocks.
* The addresses of the CSS and JavaScript files change with the files, so browsers load a changed file at once (before: only with a new version).
* About: the versions of the services come from `versions.env` (before: fixed in the page, partly old). Deprecated services show no version. New cards for MariaDB and WordPress, with their logos. "Jupyter Notebook (JupyterHub)" is now "JupyterHub".
* The theme button shows a sun or a moon icon instead of the text "Light theme" or "Dark theme".
* Fixed the space above and below the content of all pages (it was 0, so the About page touched the footer). The welcome text and the cards on the start page are centred.
* Header menu: the entries stay in one line. Below 960px the menu is behind the button "Menu" (before: 760px), up to 1200px the e-mail address is in the title of "Log out".
* Settings: the values are blue, empty values show "–".

2.2.0 (2026-11-11)
-------------------

* New file `versions.env` with the versions of all service images: Metabase, OpenRefine, WordPress (and its installer), PostgreSQL, pgAdmin 4 and MariaDB. The app, all `task` commands and the compose files read it. The page "Auto creation" shows the images. The PostgreSQL page compares the server version with it.
* New tasks `services:*` that show, pull or build the images. `services:update-all` gets all of them.
* OpenRefine Dockerfile: fixed the download address, which mixed 3.9.5 and 3.10.1 (404). Removed `provision/openrefine/build.sh`.
* The test copy uses the PostgreSQL version of `versions.env` (before: 15.8).
* MariaDB is pinned to 13.0.2 (before: `latest`, which was 13.0.2).
* Renamed the admin pages "Configuration" to "Settings" and "Service accounts" to "Auto creation". The old addresses forward. The command `service-accounts` is now `auto-creation`.
* Auto creation: separate columns for the service, how it runs, the version and a note.
* Visibility: the settings are grouped by category and service.

2.1.0 (2026-11-11)
-------------------

* New admin page **PostgreSQL** (menu Services). It shows if the database server is reachable (address and version) and if the demo database exists. For each user it shows the database, the login and whether the database is on the server.
  * "Check access" logs in as each user into the own database: OK, LOGIN FAILED, NO DATABASE or DOWN.
  * "Create" sets up a missing database (with the stored login, if there is one).
  * "Set password" sets the password in PostgreSQL to the one that the user sees on the services page.
* New admin page **pgAdmin 4** (menu Services). It shows the login file of nginx and, for each user, whether the login with the stored password is in it.
  * "Check access" requests pgAdmin 4 with the login of each user.
  * "Write login" puts the login into the file again. "Create" sets up pgAdmin 4 for a user without an account.
* The databases and users in PostgreSQL are set up with the package `dbsetupmate` (0.8.1) instead of own SQL. Errors are reported with a clear text, for example "database already exists".
* The number of a new database is the highest number in use plus one (before: the number of databases plus one). Deleted databases no longer cause a collision.
* A new database of a user counts as created even if the demo database is missing. The missing access to the demo database is written to the log.
* Services page of the users: one service per row, over the full width.

2.0.0 (2026-11-10)
-------------------

* Rewrote the web app with FastAPI (served by uvicorn). Removed Flask, Flask-Login, Flask-SQLAlchemy, Flask-Migrate and gunicorn.
* Removed Redis and RQ. Long-running jobs (registration, dataset import, setup of containers, prepared accounts) run as background tasks of FastAPI. Their state is stored in the new table `background_tasks`.
* Added the JSON API `/api/health`, `/api/tasks/{id}` and `/api/services/status`.
* Added the setting `ENABLE_API_DOCS`. The FastAPI docs are off in production by default.
* New UI with one stylesheet and one script of the app. No files from a CDN.
* Forms that change data use POST with a CSRF token. Messages are shown once and no longer come from the address of the page.
* Replaced the `flask` commands with `python -m app.cli <command>`. Migrations use Alembic directly.
* Added tests for the app (`task app:test`, `task app:coverage`) and an end-to-end check for the Docker test copy.
* Added sample env files and exercises in `samples/` (`task app:init-env`).
* Removed dead code: test pages, unused templates, commented code, the broken "generate bash commands" admin actions, unused helper functions and command line blocks of the service modules.
* Renamed `FLASK_SECRET_KEY` to `SECRET_KEY` (the old name still works).
* The settings use `pydantic-settings`. Wrong values (for example `MAIL_PORT=abc` or `CREATE_METABASE_SERVICE=maybe`) stop the start with a message that names the variable. Passwords and keys are hidden in logs and on the admin pages.
* Environment variables now win over the values in the env file (before: the env file won).
* Lists (`ALLOWED_FQDN_FOR_EMAILS`, `SYSTEM_ADMINS`, `SERVICES_UI`) can be separated by `;` or `,`, also as `['a', 'b']`. E-mail domains and admin addresses are compared without case.
* If the SMTP server cannot be reached, the log shows one line with the server, the port and what to check, not a traceback. Added the setting `MAIL_TIMEOUT_SEC` (default: 10 seconds, before: 30) and the command `check-mail`.
* Moved the settings `CREATE_<NAME>_SERVICE` from the env file into the database (table `service_settings`). Admins change them on the new page **Admin → Service accounts** or with `python -m app.cli service-accounts`. The migration copies the old values once.
* The pages use the full width of the window. More space above the admin menu.
* Dark mode: the button in the header switches between the light and the dark theme. The choice is stored in the browser. Without a choice, the system setting decides.
* The font is a bit bigger on all pages (17 px instead of 16 px).
* Admin menu: the new drop-down menu "Services" holds Metabase, OpenRefine and Service accounts. The access check (basic auth) moved to the OpenRefine page (button "Check access"). The old address forwards to it.
* Configuration page: the names and ports of the accounts (`*_PREFIX`, `*_OFFSET`) are shown in the block of their service.
* Background tasks no longer wait forever. A task fails when the worker process that runs it is gone (restart, crash) or when it runs for more than 30 minutes (before: 2 hours). The page stops waiting after 15 minutes or when the server does not know the task. New column `background_tasks.worker_pid`.
* Before a Metabase or OpenRefine container is created, the app checks that the image (name and version) is on the server or in the registry. If not, nothing is changed: "Create again" keeps the old container. The admin page of the service shows the state of the image and, if it is missing, the command that gets it.
* Added the command `show-config` and the tasks `setup`, `app:start`, `app:cli`, `app:config` and `dev:*` (development in Docker with `compose.yml` and `compose.services.yml`).

1.3.0 (2026-11-10)
-------------------

* Moved the env files to the folder `envs/`.
* Excluded `envs/` from git (`.gitignore`) and the Docker image (`.dockerignore`).
* Updated the env file paths in `compose.services.yml`, `compose.prod.yaml` (default: `envs/.env`) and `tests/testenv/compose.yaml`.
* Changed the default `ENV_FILE_NAME` to `envs/webapp-dev-local.env` in `Taskfile.yaml` and `helpers.py`.
* Updated the env file path of the test copy in `taskfiles/Taskfile_testenv.yaml`.
* Described the folder `envs/` in `README.md`.

1.2.0 (2026-11-08)
-------------------

* Migrating code from the other repository to this - this bring a lot of new features into the application

1.2.0 (2026-03-22)
-------------------

* Added citation details for the modular teaching assistance system.
* Added BibTeX citation section to `README.md`.

1.1.0 (2024-03-07)
-------------------

* Added virtual environment creation scripts.
* Configured initial documentation suite using Sphinx.
* Fixed minor typo in `README.md`.

1.0.0 (2021-05-16)
-------------------

* Initial release of `mta-system`.
* Added core application code for the `mta-system` Flask webserver, static files, and HTML templates.
* Added data importer module along with initial datasets.
* Added deployment requirements files, production startup scripts, and `.env` setup scripts with documentation.
* Integrated logging configurations and removed debug print statements.
* Added administrative feature to manage JupyterHub users via the web UI.
* Fixed registration handling for invalid configuration inputs.
* Fixed server metrics display to function when Docker is not running.
* Initialized system documentation and added `README.md`.
