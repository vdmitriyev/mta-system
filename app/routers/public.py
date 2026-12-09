"""Pages for everybody: home, about, registration, login"""

import hmac
import logging

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request

from app.captcha import generate_captcha
from app.config import get_settings
from app.models import Users
from app.security import AttemptLimiter, csrf_protect, make_hash, verify_hash
from app.service_settings import DEPRECATED_SERVICES
from app.tasks import enqueue, get_task
from app.users import (
    account_login_block,
    email_hash,
    find_user_by_hash,
    is_email_in_allowed_fqdn_list,
    needs_login_alert,
    pin_hash,
    record_login,
    register_user_task,
    send_login_alert,
    validate_credentials,
)
from app.web import Page, flash, login_user, logout_user, redirect

SESSION_CAPTCHA_KEY = "captcha"
REGISTRATION_KIND = "registration"

logger = logging.getLogger(__name__)
router = APIRouter(include_in_schema=False)
login_limiter = AttemptLimiter(max_attempts=10, window_seconds=15 * 60)
# wrong captchas and course codes per client address: the course code cannot be guessed
registration_limiter = AttemptLimiter(max_attempts=10, window_seconds=15 * 60)
CAPTCHA_ERROR = "The captcha is not correct. Enter the digits of the new picture."
CODE_ERROR = "The course code is not correct. Ask your instructor for it."


@router.get("/")
@router.get("/index")
def index(page: Page = Depends()):
    return page.render("index.html")


# services on the About page: key, name, image, text
ABOUT_SERVICES = [
    (
        "pgadmin4",
        "pgAdmin 4",
        "pgadmin4-screen.png",
        "Web interface to manage PostgreSQL databases.",
    ),
    (
        "postgresql",
        "PostgreSQL",
        "postgresql-logo.png",
        "Relational database. Each user gets an own database.",
    ),
    (
        "metabase",
        "Metabase",
        "metabase-screen.png",
        "Dashboards and questions on your data.",
    ),
    (
        "openrefine",
        "OpenRefine",
        "openrefine-screen.png",
        "Tool to clean and transform data.",
    ),
    (
        "mariadb",
        "MariaDB",
        "mariadb-logo.svg",
        "Relational database for WordPress. Each user gets an own database.",
    ),
    (
        "wordpress",
        "WordPress",
        "wordpress-logo.svg",
        "Your own website with WordPress.",
    ),
    (
        "sqlmate",
        "sqlmate",
        None,
        "SQL exercises with feedback at once.",
    ),
    (
        "surveylite",
        "SurveyLite",
        None,
        "Anonymous surveys of your course.",
    ),
    ("nifi", "Apache NiFi", "nifi-screen.png", "Data flows between systems."),
    (
        "jupyterhub",
        "JupyterHub",
        "jupyterhub-screen.png",
        "Jupyter Notebooks for Python in a browser.",
    ),
]

ABOUT_ICONS = {
    "mariadb": "database",
    "wordpress": "edit",
    "sqlmate": "database",
    "surveylite": "edit",
}


def about_services() -> list[dict]:
    """The services with the versions of versions.env (none for deprecated services)"""

    settings = get_settings()
    services = []
    for key, name, image, text in ABOUT_SERVICES:
        deprecated = key in DEPRECATED_SERVICES
        services.append(
            {
                "name": name,
                "image": image,
                # without an image: an icon on the card
                "icon": ABOUT_ICONS.get(key, "box"),
                "text": text,
                "status": "deprecated" if deprecated else "supported",
                "version": (
                    None if deprecated else getattr(settings, f"{key}_version", None)
                ),
            }
        )
    return services


@router.get("/about")
def about(page: Page = Depends()):
    return page.render("about.html", services=about_services())


def _registration_form(
    page: Page, email: str = "", error: str = None, status_code: int = None
):
    """Shows the registration form with a new captcha"""

    captcha_txt, captcha_png = generate_captcha(add_noise=True)
    page.request.session[SESSION_CAPTCHA_KEY] = make_hash(
        captcha_txt, get_settings().hash_key_hidden.get_secret_value()
    )
    return page.render(
        "register.html",
        status_code=status_code or (400 if error else 200),
        captcha_image=captcha_png,
        email=email,
        error=error,
    )


def registration_error(email: str, code: str, captcha: str, captcha_hash: str):
    """Checks the registration form. Returns the error text (None if all is right)."""

    settings = get_settings()
    if not email:
        return "Enter your e-mail address."
    try:
        validate_email(email, check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError as error:
        return f"This e-mail address is not valid: {error}"
    if not is_email_in_allowed_fqdn_list(email, settings.allowed_fqdn_for_emails):
        return "Use the e-mail address of your organization."
    # the captcha first: each try of a course code needs a new captcha
    if not verify_hash(
        captcha.strip(), captcha_hash, settings.hash_key_hidden.get_secret_value()
    ):
        return CAPTCHA_ERROR
    if not hmac.compare_digest(
        code.strip().upper().encode(), settings.course_security_code.upper().encode()
    ):
        return CODE_ERROR
    return None


@router.get("/register")
def register_form(page: Page = Depends()):
    return _registration_form(page)


@router.post("/register", dependencies=[Depends(csrf_protect)])
def register(
    background_tasks: BackgroundTasks,
    page: Page = Depends(),
    email: str = Form(""),
    code: str = Form(""),
    captcha: str = Form(""),
):
    email = email.strip().lower()
    # each captcha is valid for one attempt
    captcha_hash = page.request.session.pop(SESSION_CAPTCHA_KEY, None)

    client = _client(page.request)
    if registration_limiter.is_blocked(client):
        logger.warning("Registration from %s was blocked: too many wrong tries", client)
        return _registration_form(
            page,
            email=email,
            error="Too many wrong course codes or captchas. Wait 15 minutes and try again.",
            status_code=429,
        )
    error = registration_error(email, code, captcha, captcha_hash)
    if error:
        if error in (CAPTCHA_ERROR, CODE_ERROR):
            registration_limiter.add_failure(client)
        logger.warning("Registration of %r was rejected: %s", email, error)
        return _registration_form(page, email=email, error=error)

    logger.info("Registration started: %s", email)
    task = enqueue(
        background_tasks, page.db, REGISTRATION_KIND, register_user_task, email
    )
    return redirect(f"/register/status/{task.public_id}")


@router.get("/register/status/{task_id}")
def register_status(task_id: str, page: Page = Depends()):
    task = get_task(page.db, task_id)
    if task is None or task.kind != REGISTRATION_KIND:
        return page.render(
            "error.html",
            status_code=404,
            title="Registration not found",
            detail="This registration does not exist. Register again.",
        )
    return page.render("register_status.html", task=task)


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _login_key(request: Request, email: str) -> str:
    return f"{_client(request)}|{email}"


def _login(
    page: Page,
    background_tasks: BackgroundTasks,
    u_hash: str,
    p_hash: str,
    limiter_key: str,
    method: str,
    email: str = "",
):
    known = find_user_by_hash(page.db, u_hash)

    def finish(result: str, user: Users | None) -> None:
        # the e-mail goes out after the response: a slow SMTP server does not delay it
        if needs_login_alert(page.db, user, result):
            background_tasks.add_task(
                send_login_alert, user.email, method, result, _client(page.request)
            )
        record_login(page.db, user.itid if user else None, method, result)

    # per client (also for unknown e-mails) and per account (all clients together)
    wait = account_login_block(page.db, known.itid if known else None)
    if wait is None and login_limiter.is_blocked(limiter_key):
        wait = "15 minutes"
    if wait is not None:
        finish("blocked", known)
        return page.render(
            "login.html",
            status_code=429,
            email=email,
            error=f"Too many failed logins. Wait {wait} and try again.",
        )

    user = validate_credentials(page.db, u_hash, p_hash)
    if user is None:
        login_limiter.add_failure(limiter_key)
        finish("failed", known)
        return page.render(
            "login.html",
            status_code=401,
            email=email,
            error="The e-mail or the PIN is not correct.",
        )

    login_limiter.reset(limiter_key)
    login_user(page.request, user)
    finish("success", user)
    logger.info("User %s logged in", user.itid)
    return redirect("/services")


@router.get("/login")
def login_form(
    background_tasks: BackgroundTasks,
    page: Page = Depends(),
    uHash: str = None,
    pHash: str = None,
):
    """Shows the login form. The link in the registration e-mail logs in directly."""

    if uHash and pHash:
        return _login(
            page,
            background_tasks,
            uHash,
            pHash,
            _login_key(page.request, uHash),
            "link",
        )
    if page.user is not None:
        return redirect("/services")
    return page.render("login.html", email="", error=None)


@router.post("/login", dependencies=[Depends(csrf_protect)])
def login(
    background_tasks: BackgroundTasks,
    page: Page = Depends(),
    email: str = Form(""),
    pin: str = Form(""),
):
    email = email.strip().lower()
    return _login(
        page,
        background_tasks,
        email_hash(email),
        pin_hash(pin.strip()),
        _login_key(page.request, email),
        "form",
        email=email,
    )


@router.post("/logout", dependencies=[Depends(csrf_protect)])
def logout(request: Request):
    logout_user(request)
    flash(request, "You are logged out.", "success")
    return redirect("/login")
