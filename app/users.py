"""Users: lookup, login data and registration"""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import provisioning
from app.config import (
    JUPYTERHUB_USER_PREFIX,
    MARIADB_DB_PREFIX,
    MARIADB_USER_PREFIX,
    METABASE_PORT_OFFSET,
    NIFI_PORT_OFFSET,
    NIFI_USER_PREFIX,
    OPENREFINE_PORT_OFFSET,
    OPENREFINE_USER_PREFIX,
    PGADMIN4_USER_PREFIX,
    POSTGRESQL_DB_PREFIX,
    POSTGRESQL_USER_PREFIX,
    WORDPRESS_PORT_OFFSET,
    WORDPRESS_USER_PREFIX,
    get_settings,
)
from app.emails import email_content, render_text, send_email
from app.models import SERVICE_MODELS, LoginHistory, PostgreSQLService, Users
from app.provisioning import email_to_tokens
from app.security import generate_pin, make_hash, random_string
from app.service_settings import SERVICES, creates_accounts
from app.services import docker_ctl, postgresql
from app.tasks import TaskError, set_about_user
from app.timeutil import local_text, utc_now

logger = logging.getLogger(__name__)

# Pause between two generated accounts: each one starts containers
PAUSE_BETWEEN_ACCOUNTS_SECONDS = 3


def email_to_name(email: str) -> str:
    """Forms a name from the e-mail: <name>.<surname>@domain"""

    return " ".join(email_to_tokens(email)).title()


def generate_internal_email(user_name: str, server_fqdn: str) -> str:
    """E-mail address that is used only as a login in the services"""

    if "." not in server_fqdn:
        server_fqdn = f"{server_fqdn}.loc"
    return f"{user_name}@{server_fqdn}"


def email_hash(email: str) -> str:
    return make_hash(
        email, get_settings().hash_key_links.get_secret_value(), auth_size=32
    )


def pin_hash(pin: str) -> str:
    return make_hash(
        pin, get_settings().hash_key_links.get_secret_value(), auth_size=16
    )


class EmailTaken(TaskError):
    """Another registration stored this e-mail first (users.email is unique)"""


# digits of a new PIN; an admin account opens all data, so it gets a long one
PIN_LENGTH = 4
ADMIN_PIN_LENGTH = 12


def new_pin(email: str) -> str:
    admin = email.lower() in get_settings().system_admins
    return generate_pin(ADMIN_PIN_LENGTH if admin else PIN_LENGTH)


def set_new_pin(user: Users) -> None:
    """New PIN for the user. The old PIN and the old login link stop working."""

    user.pin = new_pin(user.email)
    user.pin_hash = pin_hash(user.pin)


def find_user_by_hash(db: Session, u_hash: str) -> Users | None:
    if not u_hash:
        return None
    return (
        db.query(Users)
        .filter(Users.url_hash == u_hash, Users.deleted.is_(False))
        .order_by(Users.created_at.desc(), Users.itid.desc())
        .first()
    )


def find_user_by_email(db: Session, email: str) -> Users | None:
    return (
        db.query(Users)
        .filter(Users.email == email, Users.deleted.is_(False))
        .order_by(Users.itid.asc())
        .first()
    )


def validate_credentials(db: Session, u_hash: str, p_hash: str) -> Users | None:
    """Gets the user with this e-mail hash and PIN hash"""

    if not u_hash or not p_hash:
        return None
    return (
        db.query(Users)
        .filter(
            Users.url_hash == u_hash,
            Users.pin_hash == p_hash,
            Users.deleted.is_(False),
            Users.active.is_(True),
        )
        .first()
    )


def deleted_email(email: str) -> str:
    """E-mail of a deleted user: date and 4 random characters in front, e.g.
    deleted-20261113-a1b2-sam@uni.example. The address is free for a new registration.
    """

    stamp = datetime.now(UTC).strftime("%Y%m%d")
    prefix = f"deleted-{stamp}-{uuid.uuid4().hex[:4]}-"
    return (prefix + email)[: Users.email.type.length]


def stop_user_containers(db: Session, user_id: int) -> list[str]:
    """Stops the Docker containers of the user. Returns the stopped containers."""

    names = [
        container_name(service, entry)
        for service, entry in sorted(get_user_services(db, user_id).items())
    ]
    return [name for name in names if name and docker_ctl.run_action(name, "stop")]


def delete_user(db: Session, user: Users) -> tuple[str, list[str]]:
    """Marks the user as deleted, frees the e-mail and stops the containers.
    Returns the old e-mail and the stopped containers.

    The row, the service accounts and the containers stay."""

    stopped = stop_user_containers(db, user.itid)
    old_email = user.email
    user.email = deleted_email(old_email)
    user.url_hash = email_hash(user.email)
    user.deleted = True
    user.active = False
    db.commit()
    logger.info("User %s (%s) was deleted", user.itid, old_email)
    return old_email, stopped


def is_admin(user: Users | None) -> bool:
    return user is not None and user.email in get_settings().system_admins


def course_users(db: Session) -> list:
    """Gets the users of the current course, ordered by e-mail"""

    return (
        db.query(Users)
        .filter(
            Users.deleted.is_(False),
            Users.course_code == get_settings().course_security_code,
        )
        .order_by(Users.email.asc())
        .all()
    )


def access_url(user: Users) -> str:
    """Link that logs the user in"""

    return f"{get_settings().base_url}login?uHash={user.url_hash}&pHash={user.pin_hash}"


def get_user_services(db: Session, user_id: int) -> dict:
    """Gets the accounts of a user: service name -> newest row that is not deleted"""

    services = {}
    for name, model in SERVICE_MODELS.items():
        entry = (
            db.query(model)
            .filter(model.user_id == user_id, model.deleted.is_(False))
            .order_by(model.itid.desc())
            .first()
        )
        if entry is not None:
            services[name] = entry
    return services


def container_name(service: str, entry) -> str | None:
    """Name of the Docker container of a user: <prefix><service>-<port>"""

    port = getattr(entry, f"{service}_docker_port", None)
    return docker_ctl.container_name(service, port) if port is not None else None


def postgresql_uri(entry) -> str:
    """Connection string for the PostgreSQL database of a user"""

    settings = get_settings()
    return (
        f"postgresql+psycopg2://{entry.postgresql_user}:{entry.postgresql_password}"
        f"@{settings.postgresql_db_host}:{settings.postgresql_db_host_port}"
        f"/{entry.postgresql_db}"
    )


def send_access_email(user: Users) -> bool:
    """Sends the e-mail with the login link and the PIN"""

    settings = get_settings()
    link = access_url(user)
    if settings.debug:
        logger.info("Login link was made for %s", user.email)
    return send_email(
        to_email=user.email,
        subject="Registration",
        content=email_content(link=link, pin=user.pin),
        settings=settings,
    )


def services_not_ready(db: Session, user: Users) -> list[str]:
    """Names of the switched-on services in which the user has no working account"""

    names = []
    for service in SERVICES:
        if not creates_accounts(db, service.key):
            continue
        model = SERVICE_MODELS[service.key]
        ready = (
            db.query(model.itid)
            .filter(
                model.user_id == user.itid,
                model.deleted.is_(False),
                model.created.is_(True),
            )
            .first()
        )
        if ready is None:
            names.append(service.name)
    return names


def is_email_in_allowed_fqdn_list(email: str, allowed_email_fqdn: list) -> bool:
    """Checks that the domain of the e-mail is allowed. An empty list allows all domains."""

    if "@" not in email:
        return False
    if not allowed_email_fqdn:
        return True
    domain = email.rsplit("@", 1)[-1].strip().lower()
    return domain in {item.lower().lstrip("@") for item in allowed_email_fqdn}


def next_account_number(db: Session) -> int:
    """Gets the number of the next account. Names and ports of the services contain it.

    The number is free only until a user row stores it: see register_new_user.
    """

    stored = db.query(func.max(Users.account_number)).scalar() or 0
    if creates_accounts(db, "postgresql"):
        number = postgresql.next_database_number()
        if number is not None:
            return max(number, stored + 1)
        # the user is registered anyway; the database can be created later
        logger.warning("PostgreSQL is not reachable: the app chooses the number")
    numbers = [stored, db.query(func.max(Users.itid)).scalar() or 0]
    for (name,) in db.query(PostgreSQLService.postgresql_db):
        suffix = (name or "").rsplit("_", 1)[-1]
        if suffix.isdigit():
            numbers.append(int(suffix))
    return max(numbers) + 1


# Tries to store a new user with a free account number (parallel registrations)
ACCOUNT_NUMBER_TRIES = 20


def assign_available_account(db: Session, email: str) -> Users | None:
    """Gives a prepared account (see generate_accounts_task) to a new user"""

    user = (
        db.query(Users)
        .filter(Users.is_user_assigned.is_(False), Users.deleted.is_(False))
        .order_by(Users.itid)
        .first()
    )
    if user is None:
        return None

    user.email = email
    user.is_user_assigned = True
    user.url_hash = email_hash(email)
    if is_admin(user):
        set_new_pin(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise EmailTaken(f"{email} is already registered")
    return user


def register_new_user(db: Session, email: str, is_assigned: bool = True) -> Users:
    """Creates a user and the accounts of the user in the services"""

    settings = get_settings()
    password = random_string()
    pin = new_pin(email)

    # the unique account_number reserves the number: a parallel registration that
    # got the same number fails to store it and takes the next one
    number = next_account_number(db)
    for _ in range(ACCOUNT_NUMBER_TRIES):
        suffix = str(number).zfill(2)
        postgresql_user = f"{POSTGRESQL_USER_PREFIX}_{suffix}"
        user = Users(
            email=email,
            internal_email=generate_internal_email(
                postgresql_user, settings.server_fqdn
            ),
            account_number=number,
            url_hash=email_hash(email),
            pin=pin,
            pin_hash=pin_hash(pin),
            course_code=settings.course_security_code,
            is_user_assigned=is_assigned,
        )
        db.add(user)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if find_user_by_email(db, email) is not None:
                raise EmailTaken(f"{email} is already registered")
            logger.warning("Account number %s is taken, the next one is tried", number)
            number = max(number + 1, next_account_number(db))
    else:
        raise TaskError("No free account number was found. Try again.")

    wordpress_port = number + WORDPRESS_PORT_OFFSET
    steps = [
        lambda: provisioning.postgresql_service_user(
            db, user.itid, f"{POSTGRESQL_DB_PREFIX}_{suffix}", postgresql_user, password
        ),
        lambda: provisioning.pgadmin4_user(
            db, user.itid, f"{PGADMIN4_USER_PREFIX}_{suffix}", password
        ),
        lambda: provisioning.metabase_user(
            db, user.itid, user.internal_email, password, number + METABASE_PORT_OFFSET
        ),
        lambda: provisioning.openrefine_user(
            db,
            user.itid,
            f"{OPENREFINE_USER_PREFIX}_{suffix}",
            password,
            number + OPENREFINE_PORT_OFFSET,
        ),
        lambda: provisioning.jupyterhub_user(
            db, user.itid, f"{JUPYTERHUB_USER_PREFIX}_{suffix}", password
        ),
        lambda: provisioning.superset_user(
            db, user.itid, postgresql_user, password, user.internal_email
        ),
        lambda: provisioning.mariadb_user(
            db,
            user.itid,
            f"{MARIADB_DB_PREFIX}_{wordpress_port}",
            f"{MARIADB_USER_PREFIX}_{suffix}",
            password,
        ),
        lambda: provisioning.wordpress_user(
            db,
            user.itid,
            f"{WORDPRESS_USER_PREFIX}_{suffix}",
            user.internal_email,
            password,
            wordpress_port,
        ),
        lambda: provisioning.sqlmate_user(
            db, user.itid, user.email, user.internal_email
        ),
        lambda: provisioning.surveylite_participant(db, user.itid),
        lambda: provisioning.nifi_user(
            db,
            user.itid,
            f"{NIFI_USER_PREFIX}_{suffix}",
            password,
            number + NIFI_PORT_OFFSET,
        ),
    ]
    for step in steps:
        try:
            step()
        except Exception:
            # one broken service must not stop the registration
            db.rollback()
            logger.exception("A service account was not created for %s", email)

    return user


def register_user_task(db: Session, email: str) -> str:
    """Background task: registers the e-mail and sends the login data"""

    user = find_user_by_email(db, email)
    known = user is not None
    if not known:
        try:
            user = assign_available_account(db, email) or register_new_user(db, email)
        except EmailTaken:
            # a registration at the same time (e.g. a double click) was faster
            user = find_user_by_email(db, email)
            known = True
    set_about_user(db, user.itid)

    not_ready = services_not_ready(db, user)
    if not_ready:
        logger.warning(
            "Services without an account for user %s: %s",
            user.itid,
            ", ".join(not_ready),
        )
    if not send_access_email(user):
        raise TaskError(
            "Your account is set up, but we could not send the e-mail with the "
            "login data. Ask your instructor for help."
        )
    if known:
        message = "This e-mail is already registered. We sent the login data again."
    else:
        message = "Your registration is complete. Check your e-mail for the login data."
    if not_ready:
        message += (
            f" Not ready yet: {', '.join(not_ready)}. The course team sets "
            "them up later."
        )
    return message


def generate_accounts_task(db: Session, count: int) -> str:
    """Background task: prepares accounts that new users get at once"""

    for index in range(count):
        if index:
            time.sleep(PAUSE_BETWEEN_ACCOUNTS_SECONDS)
        email = f"tmp.generated{index}_{uuid.uuid4().hex[:6]}@localhost.lc"
        register_new_user(db, email, is_assigned=False)
    return f"Prepared accounts: {count}"


# Failed logins of one account, of all clients and workers together:
# (time window, failed logins in it, wait text). The longest window comes first.
ACCOUNT_LOGIN_LIMITS = (
    (timedelta(hours=24), 30, "24 hours"),
    (timedelta(minutes=15), 10, "15 minutes"),
)


def account_login_block(db: Session, user_id: int | None) -> str | None:
    """How long the account is blocked after too many failed logins (None: not blocked).

    Counts the failed logins in login_history after the last successful one, so a
    new client address does not start a new count.
    """

    if user_id is None:
        return None
    now = utc_now()
    last_success = (
        db.query(func.max(LoginHistory.created_at))
        .filter(LoginHistory.user_id == user_id, LoginHistory.result == "success")
        .scalar()
    )
    for window, limit, wait in ACCOUNT_LOGIN_LIMITS:
        since = max(now - window, last_success or now - window)
        failed = (
            db.query(func.count(LoginHistory.itid))
            .filter(
                LoginHistory.user_id == user_id,
                LoginHistory.result == "failed",
                LoginHistory.created_at > since,
            )
            .scalar()
        )
        if failed >= limit:
            return wait
    return None


# E-mails about blocked logins to an admin account: at most one in this time
LOGIN_ALERT_BLOCKED_PAUSE = timedelta(minutes=15)

LOGIN_RESULTS = {
    "success": "Logged in.",
    "failed": "Refused: the PIN or the login link was wrong.",
    "blocked": (
        "Refused: the account is blocked after too many failed logins. "
        "For the next 15 minutes, you get no e-mail about more blocked attempts."
    ),
}
LOGIN_METHODS = {"form": "e-mail and PIN", "link": "login link"}


def needs_login_alert(db: Session, user: Users | None, result: str) -> bool:
    """True if the login attempt gets an e-mail to the admin: each attempt on an admin
    account, but blocked ones at most once in LOGIN_ALERT_BLOCKED_PAUSE.

    Call it before record_login stores the attempt."""

    if not is_admin(user):
        return False
    if result != "blocked":
        return True
    recent_block = (
        db.query(LoginHistory.itid)
        .filter(
            LoginHistory.user_id == user.itid,
            LoginHistory.result == "blocked",
            LoginHistory.created_at > utc_now() - LOGIN_ALERT_BLOCKED_PAUSE,
        )
        .first()
    )
    return recent_block is None


def send_login_alert(email: str, method: str, result: str, client: str) -> None:
    """E-mail to an admin about a login attempt on the admin's account"""

    settings = get_settings()
    content = render_text(
        "login_alert",
        email=email,
        site=settings.base_url,
        result=LOGIN_RESULTS.get(result, result),
        method=LOGIN_METHODS.get(method, method),
        time=local_text(utc_now(), "%d.%m.%Y %H:%M:%S"),
        client=client,
    )
    subject = (
        "Logged in to your admin account"
        if result == "success"
        else ("Refused login to your admin account")
    )
    send_email(email, subject, content, settings)


def record_login(db: Session, user_id: int | None, method: str, result: str) -> None:
    """Stores a login attempt in the table login_history (user ID, no e-mail)"""

    try:
        db.add(LoginHistory(user_id=user_id, method=method, result=result))
        db.commit()
    except Exception:
        # the login works also if the history cannot be written
        db.rollback()
        logger.exception("The login of user %s was not stored", user_id)


def login_history(db: Session, user_id: int | None = None, limit: int = 200) -> list:
    """The newest login attempts, of all users or of one user"""

    query = db.query(LoginHistory)
    if user_id is not None:
        query = query.filter(LoginHistory.user_id == user_id)
    return query.order_by(LoginHistory.itid.desc()).limit(limit).all()


def neighbours(order: list, current: int, included=None) -> dict:
    """Previous and next ID around current in order, only of the included IDs.

    included None: all IDs. Returns {"previous", "next", "number", "count"}.
    """

    listed = [itid for itid in order if included is None or itid in included]
    position = order.index(current) if current in order else len(order)
    before = [itid for itid in listed if order.index(itid) < position]
    after = [itid for itid in listed if order.index(itid) > position]
    return {
        "previous": before[-1] if before else None,
        "next": after[0] if after else None,
        "number": listed.index(current) + 1 if current in listed else None,
        "count": len(listed),
    }
