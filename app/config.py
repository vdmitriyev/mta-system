"""Settings of the app.

Sources, highest priority first:

1. environment variables
2. the env file in ENV_FILE_NAME (default: envs/webapp-dev-local.env)
3. versions.env: the versions of the service images, shared with compose and Task
4. the defaults below

Empty values count as "not set". Wrong values stop the start with a clear message.
"""

import logging
import os
import re
from pathlib import Path
from typing import Annotated, Literal, Mapping, get_args

from dotenv import dotenv_values
from pydantic import (
    AliasChoices,
    Field,
    NonNegativeInt,
    PositiveInt,
    SecretBytes,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = os.path.join("envs", "webapp-dev-local.env")
# Versions of the service images. Also read by Taskfile.yaml and compose.services.yml.
VERSIONS_FILE = BASE_DIR / "versions.env"
SERVER_MODES = ("development", "production")
# Names of the accounts and databases that the app creates for the users
POSTGRESQL_DB_PREFIX = "bicourse_db"
POSTGRESQL_USER_PREFIX = "bicourse_user"
PGADMIN4_USER_PREFIX = "common_user"
OPENREFINE_USER_PREFIX = "common_user"
NIFI_USER_PREFIX = "nifi_user"
MARIADB_USER_PREFIX = "mariadb_user"
MARIADB_DB_PREFIX = "mariadb_wordpress_db"
WORDPRESS_USER_PREFIX = "wordpress_user"
JUPYTERHUB_USER_PREFIX = "jh_user"

# Port of a user's container = offset + number of the user
METABASE_PORT_OFFSET = 3000
OPENREFINE_PORT_OFFSET = 4000
NIFI_PORT_OFFSET = 6000
WORDPRESS_PORT_OFFSET = 7000

MAX_USERS_NGINX_GENERATE = 100

# Upper limit of an upload of the users (nginx allows a bit more, for the form data)
MAX_UPLOAD_MB = 10
# Upper limit of a file on the admin page Downloads (nginx allows 64 MB)
DOWNLOAD_MAX_MB = 50
# Upper limit of a task PDF of a project (it is also sent as an e-mail attachment)
PROJECT_TASK_MAX_MB = 20

# events that give an automatic notification (setting NOTIFICATIONS_AUTO)
NOTIFICATION_EVENTS = (
    "service",
    "dataset",
    "page",
    "download",
    "project",
    "survey",
    "version",
)

DEFAULT_SERVICES_UI = [
    "pgadmin4",
    "postgresql",
    "sqlmate",
    "metabase",
    "openrefine",
    "mariadb",
    "wordpress",
    "surveylite",
    "nifi",
    "superset",
    "jupyterhub",
]

logger = logging.getLogger(__name__)

# Version of a Docker image ("tag"), e.g. v0.57.3 or 3.10.1
ImageVersion = Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")]

# Lists in env files are separated by ";": "a@x.org; b@x.org"
SemicolonList = Annotated[list[str], NoDecode]
Port = Annotated[int, Field(ge=1, le=65535)]


# Production refuses these: the values of samples/ and the defaults of the passwords
SAMPLE_VALUE = re.compile(r"change-me", re.IGNORECASE)
SAMPLE_COURSE_CODE = "CODE"
DEFAULT_POSTGRESQL_PASSWORD = (
    "postgres"  # nosec B105: the default that production refuses
)
MIN_SECRET_KEY_LENGTH = 32
# secrets that must not keep a value of samples/ in production
SAMPLE_CHECKED_SECRETS = (
    "secret_key",
    "hash_key_hidden",
    "hash_key_links",
    "postgresql_admin_password",
    "postgresql_demo_password",
    "postgresql_demo_user_readonly_password",
    "mariadb_admin_password",
    "mail_password",
    "superset_password",
    "sqlmate_api_key",
    "surveylite_api_key",
)
# passwords of the PostgreSQL service (published on all interfaces in production)
POSTGRESQL_PASSWORDS = (
    "postgresql_admin_password",
    "postgresql_demo_password",
    "postgresql_demo_user_readonly_password",
)


class ConfigError(Exception):
    """A required setting is missing or wrong"""


class Settings(BaseSettings):
    """All settings of the app. The environment variable of a field is its name in upper case."""

    model_config = SettingsConfigDict(
        case_sensitive=False,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    # ---- mode ----
    target_server: Literal["development", "production"] = "development"
    # None: on in development, off in production
    enable_api_docs: bool | None = Field(None, validate_default=True)

    # ---- secrets ----
    secret_key: SecretStr
    hash_key_hidden: SecretBytes
    hash_key_links: SecretBytes
    # None: on in production, off in development
    session_cookie_secure: bool | None = Field(None, validate_default=True)
    session_max_age_days: PositiveInt = 30

    # ---- course ----
    course_security_code: str = "CODE"
    course_name_title: str | None = None
    server_fqdn: str = "localhost"
    # port of HTTPS (nginx) for the users, in the links of the app (dev setup: 51443)
    https_port: Port = 443
    system_admins: SemicolonList = []
    allowed_fqdn_for_emails: SemicolonList = []
    services_ui: SemicolonList = Field(
        default_factory=lambda: list(DEFAULT_SERVICES_UI)
    )
    max_user_accounts_to_create: PositiveInt = 5
    # automatic notifications for the users (page Notifications): which events
    notifications_auto: SemicolonList = Field(
        default_factory=lambda: list(NOTIFICATION_EVENTS)
    )
    # containers that the nightly job stops (python -m app.cli stop-containers, ofelia)
    night_stop_services: SemicolonList = Field(
        default_factory=lambda: ["metabase", "openrefine"]
    )

    # ---- database of the app (relative paths start at the project folder) ----
    mtas_db_path: Path = Path("data", "mta-system.db")

    # ---- files that the users submit for the exercises ----
    submissions_dir: Path = Path("submissions")
    # limit of one upload (one file, and all files of one upload together)
    submission_max_file_mb: Annotated[int, Field(ge=1, le=MAX_UPLOAD_MB)] = (
        MAX_UPLOAD_MB
    )
    # files of a user per exercise
    submission_max_files: PositiveInt = 5
    # files that the users can download (admin page Downloads)
    downloads_dir: Path = Path("data", "downloads")
    # task PDFs of the student projects (admin page Projects)
    student_projects_dir: Path = Path("student_projects")

    # backups of db-backup (task prod:backup) of each kind that stay; 0: all stay
    backup_keep: Annotated[int, Field(ge=0)] = 14

    # ---- e-mail ----
    mail_server: str = "localhost"
    mail_port: Port = 587
    mail_username: str | None = None
    mail_password: SecretStr | None = None
    mail_default_sender: str | None = None
    mail_timeout_sec: PositiveInt = 10
    # last line of the e-mails (registration, notifications)
    mail_signature: str = "Course Team"

    # ---- PostgreSQL service ----
    postgresql_db_host: str = "localhost"
    postgresql_db_host_port: Port = 5432
    postgresql_db_name: str = "postgres"
    postgresql_admin_user: str = "postgres"
    postgresql_admin_password: SecretStr = SecretStr("postgres")
    postgresql_demo_db: str = "db_demo"
    postgresql_demo_user: str = "db_user_demo"
    postgresql_demo_password: SecretStr = SecretStr("postgres")
    postgresql_demo_user_readonly: str = "db_user_demo_ro"
    postgresql_demo_user_readonly_password: SecretStr = SecretStr("postgres")

    # ---- MariaDB service ----
    mariadb_db_host: str = "localhost"
    mariadb_db_host_port: Port = 3306
    mariadb_admin_user: str = "mariadb"
    mariadb_admin_password: SecretStr = SecretStr("mariadb")
    # MariaDB as the WordPress containers reach it (empty: MARIADB_DB_HOST)
    wordpress_db_host: str | None = None

    # ---- nginx basic auth (NGINX_BASIC_AUTH_DIR_ABSOLUTE wins over NGINX_BASIC_AUTH_DIR) ----
    nginx_basic_auth_dir: str = Field(
        ".htpasswd_nginx",
        validation_alias=AliasChoices(
            "nginx_basic_auth_dir_absolute", "nginx_basic_auth_dir"
        ),
    )
    nginx_basic_auth_common_db: str = "common-basic-auth.db"
    nginx_basic_auth_file_extension: str = ".htpasswd"

    # ---- containers of the users ----
    # not set: the default network of Docker (enough for an app outside Docker)
    docker_network_name: str | None = None
    # in front of the names of the containers and volumes, e.g. "mtas-testenv-"
    container_name_prefix: Annotated[
        str, Field(pattern=r"^([a-z0-9][a-z0-9_.-]*)?$")
    ] = ""
    # false: no ports on the host, the containers are reached by their names only
    container_publish_ports: bool = True
    # versions of the images that the app starts for each user
    # no defaults here: they are in versions.env
    metabase_version: ImageVersion
    openrefine_version: ImageVersion
    wordpress_version: ImageVersion
    wordpress_cli_version: ImageVersion
    # versions of the shared services (compose.services.yml)
    postgresql_version: ImageVersion
    pgadmin4_version: ImageVersion
    mariadb_version: ImageVersion
    sqlmate_version: ImageVersion
    surveylite_version: ImageVersion
    # empty: the app reaches Metabase by the name of the container (app in Docker)
    metabase_base_url: str | None = None
    metabase_try_count: PositiveInt = 3
    metabase_try_sleep_sec: NonNegativeInt = 30
    superset_base_url: str | None = None
    superset_login: str | None = None
    superset_password: SecretStr | None = None

    # ---- sqlmate (SQL exercises) and surveylite (anonymous surveys) ----
    # API addresses as the app reaches them (in Docker: by the names of the services)
    sqlmate_api_url: str = "http://sqlmate-service:5353/sqlmate/api/v1"
    sqlmate_api_key: SecretStr | None = None
    # public address for the users (empty: https://<SERVER_FQDN>/sqlmate/)
    sqlmate_url: str | None = None
    surveylite_api_url: str = "http://surveylite-service:5001/api/v1"
    surveylite_api_key: SecretStr | None = None
    # public address for the users (empty: https://<SERVER_FQDN>/surveylite/)
    surveylite_url: str | None = None
    # label of the new participants in SurveyLite, the same for all users (empty: no label)
    surveylite_participant_label: Annotated[str | None, Field(max_length=200)] = None
    # pages read the survey status of a user at most once in this time (0: each time)
    surveylite_refresh_sec: NonNegativeInt = 60
    service_api_timeout_sec: PositiveInt = 10

    @field_validator("target_server", mode="before")
    @classmethod
    def _lower_case(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("enable_api_docs")
    @classmethod
    def _api_docs_default(cls, value: bool | None, info: ValidationInfo) -> bool:
        if value is None:
            return info.data.get("target_server") != "production"
        return value

    @field_validator("session_cookie_secure")
    @classmethod
    def _cookie_default(cls, value: bool | None, info: ValidationInfo) -> bool:
        if value is None:
            return info.data.get("target_server") == "production"
        return value

    @field_validator(
        "system_admins",
        "allowed_fqdn_for_emails",
        "services_ui",
        "night_stop_services",
        "notifications_auto",
        mode="before",
    )
    @classmethod
    def _split_list(cls, value):
        """Accepts "a;b", "a, b" and "['a', 'b']" """

        if isinstance(value, str):
            value = value.strip().removeprefix("[").removesuffix("]")
            value = re.split(r"[;,]", value)
        if isinstance(value, (list, tuple)):
            return [
                str(item).strip(" \t'\"") for item in value if str(item).strip(" \t'\"")
            ]
        return value

    @field_validator("surveylite_participant_label", mode="before")
    @classmethod
    def _blank_is_none(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("system_admins")
    @classmethod
    def _lower_case_emails(cls, value: list[str]) -> list[str]:
        return [email.lower() for email in value]

    @field_validator("allowed_fqdn_for_emails")
    @classmethod
    def _clean_domains(cls, value: list[str]) -> list[str]:
        return [domain.lower().lstrip("@") for domain in value]

    @field_validator(
        "mtas_db_path", "submissions_dir", "downloads_dir", "student_projects_dir"
    )
    @classmethod
    def _db_path_in_project(cls, value: Path) -> Path:
        return value if value.is_absolute() else BASE_DIR / value

    @field_validator("nginx_basic_auth_dir")
    @classmethod
    def _auth_dir_in_project(cls, value: str) -> str:
        return os.path.join(BASE_DIR, value)

    @model_validator(mode="after")
    def _own_secrets_in_production(self) -> "Settings":
        """Production does not start with the values of samples/ or default passwords"""

        if not self.production:
            return self
        problems = []
        for name in SAMPLE_CHECKED_SECRETS:
            value = _secret_text(getattr(self, name))
            if value and SAMPLE_VALUE.search(value):
                problems.append(f"{name.upper()} still has the value of samples/")
        for name in POSTGRESQL_PASSWORDS:
            if _secret_text(getattr(self, name)) == DEFAULT_POSTGRESQL_PASSWORD:
                problems.append(f"{name.upper()} is the default password, set your own")
        if len(_secret_text(self.secret_key)) < MIN_SECRET_KEY_LENGTH:
            problems.append(
                f"SECRET_KEY needs at least {MIN_SECRET_KEY_LENGTH} characters"
            )
        if self.course_security_code.strip().upper() == SAMPLE_COURSE_CODE:
            problems.append("COURSE_SECURITY_CODE is the sample code, set your own")
        if problems:
            raise ValueError(
                "TARGET_SERVER=production needs your own values. "
                + "; ".join(problems)
                + ". Make random values with: "
                'python -c "import secrets; print(secrets.token_hex(32))"'
            )
        return self

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        """Settings from these values and versions.env only: no environment, no env file.

        For tests.
        """

        values = {
            key.lower(): value
            for key, value in {**read_versions(), **env}.items()
            if not (isinstance(value, str) and value.strip() == "")
        }
        try:
            return cls.model_validate(values)
        except ValidationError as error:
            raise _config_error(error) from None

    @property
    def production(self) -> bool:
        return self.target_server == "production"

    @property
    def debug(self) -> bool:
        return not self.production

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.mtas_db_path}"

    @property
    def public_host(self) -> str:
        """SERVER_FQDN with HTTPS_PORT, e.g. localhost:51443 (no port for 443)"""

        if self.https_port == 443:
            return self.server_fqdn
        return f"{self.server_fqdn}:{self.https_port}"

    @property
    def base_url(self) -> str:
        return f"https://{self.public_host}/"

    @property
    def pgadmin4_url(self) -> str:
        return f"https://{self.public_host}/pgadmin4"

    @property
    def jupyterhub_url(self) -> str:
        return f"https://{self.public_host}/jupyterhub/"

    @property
    def superset_url(self) -> str:
        return f"https://{self.server_fqdn}:8089/"

    @property
    def wordpress_base_url(self) -> str:
        return f"https://{self.public_host}/wordpress/"

    @property
    def sqlmate_public_url(self) -> str:
        return _with_slash(self.sqlmate_url or f"https://{self.public_host}/sqlmate/")

    @property
    def surveylite_public_url(self) -> str:
        return _with_slash(
            self.surveylite_url or f"https://{self.public_host}/surveylite/"
        )

    def container_url(self, service: str, port: int) -> str:
        """URL of a user's container behind nginx, e.g. https://<host>/metabase/3001/"""

        return f"https://{self.public_host}/{service}/{port}/"

    def public_items(self) -> dict:
        """Settings without secrets, for the admin UI"""

        return {
            name.upper(): getattr(self, name)
            for name, field in type(self).model_fields.items()
            if not _is_secret(field.annotation)
        }


def _with_slash(url: str) -> str:
    return url if url.endswith("/") else url + "/"


def _secret_text(value) -> str:
    """The text of a SecretStr or SecretBytes (empty for None)"""

    if value is None:
        return ""
    value = value.get_secret_value()
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def _is_secret(annotation) -> bool:
    secret_types = (SecretStr, SecretBytes)
    return annotation in secret_types or any(
        arg in secret_types for arg in get_args(annotation)
    )


def _config_error(error: ValidationError) -> ConfigError:
    """Turns the errors of pydantic into one message with the names of the variables"""

    messages = []
    for item in error.errors():
        name = str(item["loc"][0]).upper() if item["loc"] else ""
        if item["type"] == "missing":
            messages.append(f"Set the environment variable {name}")
        elif name:
            messages.append(f"{name}: {item['msg']}")
        else:
            messages.append(item["msg"].removeprefix("Value error, "))
    return ConfigError("; ".join(messages))


def env_file() -> Path:
    """The env file in ENV_FILE_NAME, else the default env file"""

    name = os.environ.get("ENV_FILE_NAME")
    return Path(name) if name else BASE_DIR / DEFAULT_ENV_FILE


def read_versions() -> dict:
    """The values in versions.env (empty if the file is missing)"""

    if not VERSIONS_FILE.is_file():
        return {}
    return {
        key: value
        for key, value in dotenv_values(VERSIONS_FILE).items()
        if value is not None
    }


def load_settings() -> Settings:
    """Reads the settings from the environment, the env file and versions.env"""

    path = env_file()
    if os.environ.get("ENV_FILE_NAME") and not path.is_file():
        logger.warning("Env file does not exist: %s", path)
    if not VERSIONS_FILE.is_file():
        logger.warning("Versions file does not exist: %s", VERSIONS_FILE)
    # later files win: the env file of the app wins over versions.env
    files = tuple(file for file in (VERSIONS_FILE, path) if file.is_file())
    try:
        return Settings(_env_file=files or None)
    except ValidationError as error:
        raise _config_error(error) from None


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def set_settings(settings: Settings | None) -> None:
    global _settings
    _settings = settings
