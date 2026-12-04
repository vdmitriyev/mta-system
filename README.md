## About

**mta-system** (**m**odular **t**eaching **a**ssistance **system**) gives students hands-on experience with software. A lecturer hosts it for a course. Each student gets an own account in services such as PostgreSQL, pgAdmin 4, Metabase and OpenRefine, SQL exercises ([sqlmate](https://github.com/vdmitriyev/sqlmate)) and anonymous surveys ([SurveyLite](https://github.com/vdmitriyev/surveylite)).

## Users

* **Students** register with their e-mail address and a course code. They see the logins of their services, start their services, import sample datasets, submit their reports (PDF, TXT, MD, DOCX), take part in projects, and read the reviews and bonus points of their exercises.
* **Admins** manage the exercises and their deadlines, download the submitted files, give single students a later deadline, run projects, and write reviews and bonus points. They manage the databases, logins and containers of the users, prepare accounts, delete users, read the login history, choose the visible parts of the pages, and watch the server.
* **Projects**: students apply for a project until a deadline. The admins give each of them a task from a pool of PDF files and send it by e-mail. The students hand in the link to their GitHub or GitLab repository.

### Documentation

The documentation: https://vdmitriyev.github.io/mta-system/

| Guide | Content |
| --- | --- |
| [docs/development.md](docs/development.md) | Install, settings, run the app, Docker for development, commands, API, tests |
| [docs/deployment.md](docs/deployment.md) | Server, HTTPS certificate, pgAdmin 4 login, admin accounts, backups, submissions, downloads, projects, admin log, login history, delete users, sqlmate, SurveyLite, versions of the services |
| [HISTORY.rst](HISTORY.rst) | Changes of each version. Read it before you update a server. |

## Web UI

The page **Services** shows the logins of the services of a student:

![Page Services](docs/ui-services.png)

The page **About** lists the services of the system with their versions:

![Page About](docs/ui-about.png)

## Architecture

| Part | Technology |
| --- | --- |
| Web app | FastAPI with Jinja2 templates and uvicorn |
| Data of the app | SQLite, migrations with Alembic |
| Long jobs | Background tasks of FastAPI, state in the table `background_tasks`. No Redis, no extra worker. |
| Services of the students | One Docker container per user for Metabase, OpenRefine and WordPress. Shared PostgreSQL (set up with [dbsetupmate](https://pypi.org/project/dbsetupmate/)), pgAdmin 4 and MariaDB. |
| Production | nginx: HTTPS and the logins of the containers and of pgAdmin 4 |

```
app/
  app.py            creates the FastAPI app
  config.py         settings from environment variables
  routers/          pages (public, account, admin) and the JSON API
  tasks.py          background tasks
  users.py          login data and registration
  provisioning.py   creates the accounts of a user in the services
  services/         PostgreSQL, MariaDB, Docker, Metabase, OpenRefine, ...
  importers/        sample datasets for the PostgreSQL database of a user
  cli/              commands: python -m app.cli <command>
  templates/        HTML pages
  static/           stylesheet, script, images (no CDN)
docs/               development and deployment guides
migrations/         Alembic migrations of the SQLite database
provision/          nginx, pgAdmin 4, OpenRefine, WordPress, sqlmate, SurveyLite
samples/            samples of the env files and the exercises
tests/              tests, tests/testenv/ is the Docker test copy
```

Registration, dataset imports and new containers can take minutes. The app runs them as background tasks and answers at once.

## Supported versions of the services

`versions.env` holds the versions. `task services:versions` shows them. To change one and get the new image, see [Versions of the services](docs/deployment.md#versions-of-the-services).

| Service | Image | Version | Variable |
| --- | --- | --- | --- |
| Metabase (per user) | `metabase/metabase` | `v0.64-lts` | `METABASE_VERSION` |
| OpenRefine (per user) | `openrefine`, built from `provision/openrefine` | `3.10.1` | `OPENREFINE_VERSION` |
| WordPress (per user) | `wordpress` | `latest` | `WORDPRESS_VERSION` |
| WP-CLI (installs WordPress) | `wordpress` | `cli` | `WORDPRESS_CLI_VERSION` |
| PostgreSQL (shared) | `postgres` | `17.11` | `POSTGRESQL_VERSION` |
| pgAdmin 4 (shared) | `dpage/pgadmin4` | `9.19` | `PGADMIN4_VERSION` |
| MariaDB (shared, for WordPress) | `mariadb` | `13.0.2` | `MARIADB_VERSION` |
| sqlmate (shared, optional) | `sqlmate`, must be on the server | `1.12.0` | `SQLMATE_VERSION` |
| SurveyLite (shared, optional) | `surveylite`, must be on the server | `0.21.0` or newer | `SURVEYLITE_VERSION` |

The images come from Docker Hub, except OpenRefine, sqlmate and SurveyLite. `task services:build-sqlmate` and `task services:build-surveylite` build these two from `temp/sqlmate` and `temp/surveylite`. JupyterHub, NiFi and Superset are deprecated.

## Quick start

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) and [Task](https://taskfile.dev/).

```bash
uv venv .venv
source .venv/bin/activate   # Windows: call .venv\Scripts\activate.bat
task setup                  # dependencies, env files, database
task app:serve              # app on http://127.0.0.1:5353
```

Before `task app:serve`, change the secrets in `envs/webapp-dev-local.env`. See [Configure](docs/development.md#configure). `task setup` also creates `envs/pgadmin4-proxy.env` from `samples/pgadmin4-proxy.env`. It holds the secret of nginx and pgAdmin 4.

## Tasks

`task` lists all tasks. The main groups:

| Group | Main tasks | Guide |
| --- | --- | --- |
| `app:` | `app:serve`, `app:test`, `app:config`, `app:init-env`, `app:create-admins`, `app:cli -- <command>` | [development](docs/development.md) |
| `db:` | `db:init`, `db:upgrade`, `db:migrate`, `db:backup` | [development](docs/development.md#create-the-database-and-run-the-app) |
| `dev:` | `dev:up`, `dev:init`, `dev:logs`, `dev:down`, `dev:app-recreate`, `dev:nginx-recreate` | [development](docs/development.md#run-in-docker-for-development) |
| `prod:` | `prod:up`, `prod:down`, `prod:logs`, `prod:migrate`, `prod:app-recreate`, `prod:backup`, `prod:import-exercises`, `prod:create-admins` | [deployment](docs/deployment.md#production) |
| `prod:` nginx | `prod:cert`, `prod:cert-renew`, `prod:nginx-reload`, `prod:nginx-recreate` | [deployment](docs/deployment.md#https-certificate-lets-encrypt) |
| `prod:` cron jobs | `prod:start-cronjobs`, `prod:restart-cronjobs`, `prod:stop-containers` | [deployment](docs/deployment.md#cron-jobs-ofelia) |
| `sqlmate:` | `sqlmate:up`, `sqlmate:init`, `sqlmate:logs`, `sqlmate:down` | [deployment](docs/deployment.md#sqlmate-optional) |
| `surveylite:` | `surveylite:up`, `surveylite:logs`, `surveylite:down` | [deployment](docs/deployment.md#surveylite-optional) |
| `services:` | `services:versions`, `services:update-all`, `services:build-sqlmate`, `services:build-surveylite` | [deployment](docs/deployment.md#versions-of-the-services) |
| `testenv:` | `testenv:deploy`, `testenv:down` | [development](docs/development.md#tests) |

On a server, set `export ENV_FILE_NAME=envs/.env` before the `prod:` tasks. Without it, they use `envs/webapp-dev-local.env`. See [Production](docs/deployment.md#production).

After `prod:app-recreate` or `dev:app-recreate`, the app needs a few seconds to start. Until then, nginx answers with 502. You do not need a migration task: the app applies the migrations on each start.

## Citing - BibTeX

```bibtex
@inproceedings{Dmitriyev:2021:HandOn,
	title        = {Enable students to acquire new hands-on software experience using the modular teaching assistance system},
	author       = {Dmitriyev, Viktor and Jan{\ss}en, Christian and Solsbach, Andreas},
	year         = 2021,
	booktitle    = {INFORMATIK 2021},
	publisher    = {Gesellschaft für Informatik, Bonn},
	pages        = {91--101},
	doi          = {10.18420/informatik2021-006},
	isbn         = {978-3-88579-708-1},
	url          = {https://dl.gi.de/items/aeac2dcb-1442-4c38-ae90-64e9730c6ce9},
	pissn        = {1617-5468}
}
```

## License

* Source code: MIT
* Icons of the menu: [Bootstrap Icons](https://icons.getbootstrap.com/), MIT, copyright The Bootstrap Authors (https://github.com/twbs/icons/blob/main/LICENSE)
* Datasets: see the license in each import module or dataset
