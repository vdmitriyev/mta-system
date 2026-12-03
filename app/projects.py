"""Projects: students apply, the admin gives them tasks (PDF files) from a pool,
the students enter the link to their repository"""

import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import markdown_text
from app.config import PROJECT_TASK_MAX_MB, get_settings
from app.downloads import StoredFile
from app.emails import SUBJECT_PREFIX, Mailer, render_text, send_email
from app.models import (
    EmailBatch,
    EmailBatchItem,
    ProjectApplications,
    ProjectAssignments,
    ProjectMilestones,
    ProjectRepoLinks,
    Projects,
    ProjectTasks,
    Users,
)
from app.submissions import (
    MB,
    SubmissionError,
    Upload,
    check_content,
    split_filename,
    store_upload,
    unique_name,
)
from app.timeutil import local_text, utc_now
from app.web import send_file

logger = logging.getLogger(__name__)

CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
PDF_TYPE = "application/pdf"
APPLIED, CANCELLED = "applied", "cancelled"
SENDING, SENT, FAILED = "sending", "sent", "failed"
# e-mails of the projects on the page E-mail history
EMAIL_KIND = "project"
TASK_EMAIL, WITHDRAWN_EMAIL = "task", "withdrawn"
MAX_NOTE = 1000
MAX_COMMENT = 500
MAX_URL = 300
REPO_HOSTS = ("github.com", "gitlab.com")
HOST_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
PATH_PART = re.compile(r"^[\w.~%+-]+$")


class ProjectError(Exception):
    """The action is not possible. The message is for the user."""


# ---- projects and milestones ----


def list_projects(db: Session, only_visible: bool = False) -> list:
    query = db.query(Projects)
    if only_visible:
        query = query.filter(Projects.visible.is_(True))
    return query.order_by(Projects.sort_order.asc(), Projects.itid.asc()).all()


def get_project(db: Session, code: str) -> Projects | None:
    return db.query(Projects).filter(Projects.code == code).first()


def milestones(db: Session, project: Projects) -> list:
    return (
        db.query(ProjectMilestones)
        .filter(ProjectMilestones.project_id == project.itid)
        .order_by(
            ProjectMilestones.due_at.is_(None),
            ProjectMilestones.due_at.asc(),
            ProjectMilestones.sort_order.asc(),
            ProjectMilestones.itid.asc(),
        )
        .all()
    )


def replace_milestones(db: Session, project: Projects, rows: list) -> None:
    """rows: (values with title and description, due_at in UTC), in the order of the form"""

    db.query(ProjectMilestones).filter(
        ProjectMilestones.project_id == project.itid
    ).delete()
    for number, (values, due_at) in enumerate(rows, start=1):
        db.add(
            ProjectMilestones(
                project_id=project.itid,
                title=values["title"],
                due_at=due_at,
                description=values["description"] or None,
                sort_order=number,
            )
        )
    db.commit()


def is_open(deadline, now=None) -> bool:
    """Deadline and now in UTC. No deadline: open."""

    return deadline is None or (now or utc_now()) <= deadline


def time_left(deadline, now=None) -> str:
    """Short text for a deadline in UTC: "3 days left", "5 hours left", "passed" """

    if deadline is None:
        return ""
    seconds = (deadline - (now or utc_now())).total_seconds()
    if seconds < 0:
        return "passed"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            number = int(seconds // size)
            return f"{number} {unit}{'s' if number != 1 else ''} left"
    return "less than a minute left"


def can_apply(project: Projects, now=None) -> bool:
    return is_open(project.application_deadline, now)


def can_submit(project: Projects, now=None) -> bool:
    return is_open(project.submission_deadline, now)


def counts(db: Session) -> dict:
    """project_id -> numbers of applicants, active assignments and repository links"""

    result = {}

    def add(key, rows):
        for project_id, number in rows:
            result.setdefault(
                project_id, {"applicants": 0, "assignments": 0, "links": 0}
            )[key] = number

    add(
        "applicants",
        db.query(ProjectApplications.project_id, func.count())
        .filter(ProjectApplications.status == APPLIED)
        .group_by(ProjectApplications.project_id),
    )
    add(
        "assignments",
        db.query(ProjectAssignments.project_id, func.count())
        .filter(ProjectAssignments.withdrawn_at.is_(None))
        .group_by(ProjectAssignments.project_id),
    )
    add(
        "links",
        db.query(
            ProjectAssignments.project_id,
            func.count(func.distinct(ProjectRepoLinks.assignment_id)),
        )
        .join(
            ProjectRepoLinks, ProjectRepoLinks.assignment_id == ProjectAssignments.itid
        )
        .filter(ProjectAssignments.withdrawn_at.is_(None))
        .group_by(ProjectAssignments.project_id),
    )
    return result


def has_assignments(db: Session, project: Projects) -> bool:
    return (
        db.query(ProjectAssignments.itid)
        .filter(ProjectAssignments.project_id == project.itid)
        .first()
        is not None
    )


def delete_project(db: Session, project: Projects) -> None:
    """Deletes a project without assignments, with its tasks and files"""

    if has_assignments(db, project):
        raise ProjectError(
            "The project has assignments. Hide it instead (remove the tick “visible”)."
        )
    names = [task.stored_name for task in tasks(db, project)]
    for model in (ProjectApplications, ProjectMilestones, ProjectTasks):
        db.query(model).filter(model.project_id == project.itid).delete()
    db.delete(project)
    db.commit()
    for name in names:
        remove_file(name)


# ---- task pool ----


def max_bytes() -> int:
    return PROJECT_TASK_MAX_MB * MB


def root_dir() -> Path:
    return get_settings().student_projects_dir


def tasks(db: Session, project: Projects, include_archived: bool = True) -> list:
    query = db.query(ProjectTasks).filter(ProjectTasks.project_id == project.itid)
    if not include_archived:
        query = query.filter(ProjectTasks.archived.is_(False))
    return query.order_by(ProjectTasks.title.asc(), ProjectTasks.itid.asc()).all()


def get_task(db: Session, task_id) -> ProjectTasks | None:
    return db.get(ProjectTasks, int(task_id)) if str(task_id).isdigit() else None


def store_task_pdf(upload: Upload) -> StoredFile:
    """Checks the PDF and saves it in STUDENT_PROJECTS_DIR"""

    if not upload.filename:
        raise ProjectError("Choose a PDF file.")
    stem, ext = split_filename(upload.filename)
    if ext != ".pdf":
        raise ProjectError(f"{upload.filename}: only PDF files.")
    folder = root_dir()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        temp_path, size, sha256 = store_upload(folder, upload, ext, max_bytes())
    except SubmissionError as error:
        raise ProjectError(
            f"{upload.filename}: the file is larger than {PROJECT_TASK_MAX_MB} MB."
        ) from error
    try:
        if size == 0:
            raise ProjectError(f"{upload.filename}: the file is empty.")
        if not check_content(ext, temp_path):
            raise ProjectError(f"{upload.filename}: the content is not a PDF file.")
        stored_name = unique_name(folder, stem, ext)
        temp_path.rename(folder / stored_name)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    original = re.split(r"[\\/]", upload.filename)[-1][:255]
    return StoredFile(original, stored_name, size, sha256, PDF_TYPE)


def task_file_path(task: ProjectTasks) -> Path | None:
    """Path of the PDF; None if it is not in STUDENT_PROJECTS_DIR"""

    root = root_dir().resolve()
    path = (root / task.stored_name).resolve()
    return path if path.is_relative_to(root) else None


def task_response(task: ProjectTasks, inline: bool = True) -> FileResponse:
    return send_file(
        task_file_path(task), task.content_type, task.original_name, inline
    )


def remove_file(stored_name: str) -> None:
    path = (root_dir() / stored_name).resolve()
    if path.is_relative_to(root_dir().resolve()):
        path.unlink(missing_ok=True)


def add_task(
    db: Session, project: Projects, stored: StoredFile, title: str, description: str
) -> ProjectTasks:
    task = ProjectTasks(
        project_id=project.itid,
        title=title or stored.original_name,
        description=description or None,
        **stored.__dict__,
    )
    db.add(task)
    db.commit()
    return task


def replace_task_file(db: Session, task: ProjectTasks, stored: StoredFile) -> None:
    old_name = task.stored_name
    for key, value in stored.__dict__.items():
        setattr(task, key, value)
    db.commit()
    remove_file(old_name)


def task_was_assigned(db: Session, task: ProjectTasks) -> bool:
    return (
        db.query(ProjectAssignments.itid)
        .filter(ProjectAssignments.task_id == task.itid)
        .first()
        is not None
    )


def delete_task(db: Session, task: ProjectTasks) -> None:
    if task_was_assigned(db, task):
        raise ProjectError(
            f"“{task.title}” was assigned. Archive it instead: the history stays."
        )
    stored_name = task.stored_name
    db.delete(task)
    db.commit()
    remove_file(stored_name)


# ---- applications ----


def application(db: Session, project: Projects, user_id: int):
    return (
        db.query(ProjectApplications)
        .filter(
            ProjectApplications.project_id == project.itid,
            ProjectApplications.user_id == user_id,
        )
        .first()
    )


def apply(db: Session, project: Projects, user: Users, note: str):
    if not project.visible or not can_apply(project):
        raise ProjectError("The application deadline has passed.")
    row = application(db, project, user.itid)
    if row is None:
        row = ProjectApplications(project_id=project.itid, user_id=user.itid)
        db.add(row)
    row.status = APPLIED
    row.note = note.strip()[:MAX_NOTE] or None
    row.updated_at = utc_now()
    db.commit()
    return row


def add_applicant(db: Session, project: Projects, email: str) -> Users:
    """The admin adds a user as applicant, also after the deadline"""

    email = (email or "").strip().lower()
    user = (
        db.query(Users)
        .filter(func.lower(Users.email) == email, Users.deleted.is_(False))
        .first()
        if email
        else None
    )
    if user is None:
        raise ProjectError(f"There is no user with the e-mail “{email}”.")
    row = application(db, project, user.itid)
    if row is not None and row.status == APPLIED:
        raise ProjectError(f"{user.email} has applied already.")
    if row is None:
        row = ProjectApplications(project_id=project.itid, user_id=user.itid)
        db.add(row)
    row.status = APPLIED
    row.note = row.note or "Added by an admin"
    row.updated_at = utc_now()
    db.commit()
    return user


def cancel_application(db: Session, project: Projects, user: Users) -> None:
    row = application(db, project, user.itid)
    if row is None or row.status != APPLIED:
        raise ProjectError("You have not applied for this project.")
    if not can_apply(project):
        raise ProjectError(
            "The application deadline has passed. Ask your instructor to cancel."
        )
    if active_assignments(db, project, user.itid):
        raise ProjectError(
            "You already have a task. Ask your instructor to withdraw it first."
        )
    row.status = CANCELLED
    row.updated_at = utc_now()
    db.commit()


def applications(db: Session, project: Projects) -> list:
    """(application, user) of the project, in the order of the applications"""

    return (
        db.query(ProjectApplications, Users)
        .join(Users, Users.itid == ProjectApplications.user_id)
        .filter(
            ProjectApplications.project_id == project.itid,
            Users.deleted.is_(False),
        )
        .order_by(
            ProjectApplications.status.asc(),
            ProjectApplications.created_at.asc(),
            ProjectApplications.itid.asc(),
        )
        .all()
    )


# ---- assignments ----


def get_assignment(db: Session, assignment_id) -> ProjectAssignments | None:
    if not str(assignment_id).isdigit():
        return None
    return db.get(ProjectAssignments, int(assignment_id))


def assignments(db: Session, project: Projects) -> list:
    return (
        db.query(ProjectAssignments)
        .filter(ProjectAssignments.project_id == project.itid)
        .order_by(ProjectAssignments.assigned_at.asc(), ProjectAssignments.itid.asc())
        .all()
    )


def active_assignments(db: Session, project: Projects, user_id: int) -> list:
    return (
        db.query(ProjectAssignments)
        .filter(
            ProjectAssignments.project_id == project.itid,
            ProjectAssignments.user_id == user_id,
            ProjectAssignments.withdrawn_at.is_(None),
        )
        .order_by(ProjectAssignments.itid.asc())
        .all()
    )


def withdrawn_assignments(db: Session, project: Projects, user_id: int) -> list:
    return (
        db.query(ProjectAssignments)
        .filter(
            ProjectAssignments.project_id == project.itid,
            ProjectAssignments.user_id == user_id,
            ProjectAssignments.withdrawn_at.is_not(None),
        )
        .order_by(ProjectAssignments.withdrawn_at.asc())
        .all()
    )


def assign(
    db: Session, project: Projects, task: ProjectTasks, user_ids: list, admin: Users
) -> tuple[list, list]:
    """Gives the task to the applicants. Returns (new assignments, skipped user IDs):
    a user is skipped if the user did not apply or holds this task already."""

    if task.project_id != project.itid or task.archived:
        raise ProjectError("Choose a task of the pool that is not archived.")
    applied = {
        row.user_id for row, _user in applications(db, project) if row.status == APPLIED
    }
    holding = {
        row.user_id
        for row in db.query(ProjectAssignments).filter(
            ProjectAssignments.task_id == task.itid,
            ProjectAssignments.withdrawn_at.is_(None),
        )
    }
    created, skipped = [], []
    for user_id in dict.fromkeys(user_ids):
        if user_id not in applied or user_id in holding:
            skipped.append(user_id)
            continue
        row = ProjectAssignments(
            project_id=project.itid,
            task_id=task.itid,
            user_id=user_id,
            assigned_by=admin.itid,
            assigned_at=utc_now(),
        )
        db.add(row)
        created.append(row)
    db.commit()
    return created, skipped


def withdraw(
    db: Session, assignment: ProjectAssignments, admin: Users, comment: str
) -> None:
    comment = (comment or "").strip()
    if not comment:
        raise ProjectError(
            "Enter a comment: the student sees why the task was withdrawn."
        )
    if assignment.withdrawn_at is not None:
        raise ProjectError("The task was withdrawn already.")
    assignment.withdraw_comment = comment[:MAX_COMMENT]
    assignment.withdrawn_at = utc_now()
    assignment.withdrawn_by = admin.itid
    db.commit()


# ---- repository links ----


def check_repo_url(text: str) -> str:
    """The link to a GitHub or GitLab repository, cleaned. ProjectError if not valid."""

    text = (text or "").strip()
    if not text:
        raise ProjectError("Enter the link to your repository.")
    if len(text) > MAX_URL:
        raise ProjectError(f"The link is too long (at most {MAX_URL} characters).")
    example = "e.g. https://github.com/name/repository"
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ProjectError(f"The link is not valid. Enter it as {example}.")
    if parts.scheme.lower() != "https":
        raise ProjectError(f"The link must start with https://, {example}.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ProjectError("Enter the link without login data, “?” or “#”.")
    host = (parts.hostname or "").lower()
    labels = host.split(".")
    if not all(HOST_LABEL.match(label) for label in labels) or not (
        host in REPO_HOSTS or (labels[0] == "gitlab" and len(labels) >= 3)
    ):
        raise ProjectError(
            "Enter a link to GitHub (github.com) or GitLab (gitlab.com or "
            "gitlab.<domain>, e.g. https://gitlab.uni-example.de/...)."
        )
    path = parts.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    segments = path.split("/")[1:]
    if len(segments) < 2 or not all(PATH_PART.match(part) for part in segments):
        raise ProjectError(
            f"Enter the link to the repository itself, {example} (owner and name)."
        )
    netloc = f"{host}:{port}" if port else host
    return f"https://{netloc}/{'/'.join(segments)}"


def latest_links(db: Session, assignment_ids: list) -> dict:
    """assignment_id -> newest ProjectRepoLinks"""

    if not assignment_ids:
        return {}
    rows = (
        db.query(ProjectRepoLinks)
        .filter(ProjectRepoLinks.assignment_id.in_(assignment_ids))
        .order_by(ProjectRepoLinks.itid.asc())
        .all()
    )
    return {row.assignment_id: row for row in rows}


def link_history(db: Session, assignment_id: int) -> list:
    return (
        db.query(ProjectRepoLinks)
        .filter(ProjectRepoLinks.assignment_id == assignment_id)
        .order_by(ProjectRepoLinks.itid.desc())
        .all()
    )


def save_repo_link(
    db: Session, assignment: ProjectAssignments, user: Users, text: str
) -> ProjectRepoLinks | None:
    """Saves the link of the student. None: the link did not change."""

    project = db.get(Projects, assignment.project_id)
    if assignment.user_id != user.itid or assignment.withdrawn_at is not None:
        raise ProjectError("This task is not assigned to you.")
    if not can_submit(project):
        raise ProjectError("The submission deadline has passed.")
    url = check_repo_url(text)
    latest = latest_links(db, [assignment.itid]).get(assignment.itid)
    if latest is not None and latest.url == url:
        return None
    row = ProjectRepoLinks(
        assignment_id=assignment.itid, user_id=user.itid, url=url, created_at=utc_now()
    )
    db.add(row)
    db.commit()
    return row


# ---- e-mails ----

# placeholders of the e-mail with the task: each student gets the own values
PLACEHOLDERS = {
    "{task}": "title of the task",
    "{file}": "name of the PDF file",
}


def project_email_values(db: Session, project: Projects) -> dict:
    return {
        "project": project,
        "link": f"{get_settings().base_url}projects",
        "milestones": [
            {"title": row.title, "due": local_text(row.due_at)}
            for row in milestones(db, project)
        ],
        "submission_deadline": local_text(project.submission_deadline),
    }


def email_values(db: Session, assignment: ProjectAssignments) -> dict:
    project = db.get(Projects, assignment.project_id)
    return {
        **project_email_values(db, project),
        "task": db.get(ProjectTasks, assignment.task_id),
        "user": db.get(Users, assignment.user_id),
        "assignment": assignment,
    }


def default_task_subject(project: Projects) -> str:
    return f"Project {project.title}: your task"


def default_task_body(db: Session, project: Projects) -> str:
    """The text of app/templates/emails/project_task_body.txt, with placeholders"""

    text = render_text("project_task_body", **project_email_values(db, project))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def task_subject(project: Projects) -> str:
    """The subject without the prefix [MTA-SYSTEM] (the e-mail adds it)"""

    return project.email_subject or default_task_subject(project)


def task_body(db: Session, project: Projects) -> str:
    return project.email_body or default_task_body(db, project)


def save_task_email(db: Session, project: Projects, subject: str, body: str) -> None:
    """Stores the edited e-mail. The default texts are not stored: they follow
    later changes of the project (title, milestones, deadline)."""

    subject = " ".join((subject or "").split())[:200]
    body = (body or "").replace("\r\n", "\n").strip()
    project.email_subject = (
        None if subject in ("", default_task_subject(project)) else subject
    )
    project.email_body = None if body in ("", default_task_body(db, project)) else body
    db.commit()


def fill(text: str, task: ProjectTasks) -> str:
    values = {"{task}": task.title, "{file}": task.original_name}
    for placeholder, value in values.items():
        text = text.replace(placeholder, value)
    return text


def task_email(db: Session, assignment: ProjectAssignments) -> tuple:
    """(subject, plain text, HTML) of the e-mail with the task for one student"""

    project = db.get(Projects, assignment.project_id)
    task = db.get(ProjectTasks, assignment.task_id)
    subject = fill(task_subject(project), task)
    text = render_text("project_task", text=fill(task_body(db, project), task))
    return subject, text, markdown_text.to_html(text)


def send_test_email(db: Session, assignment: ProjectAssignments, admin: Users) -> bool:
    """The e-mail of this assignment, with the attachment, to the admin"""

    subject, text, html = task_email(db, assignment)
    attachment = _attachment(db.get(ProjectTasks, assignment.task_id))
    if attachment is None:
        return False
    return send_email(
        admin.email,
        f"[Test] {subject}",
        text,
        get_settings(),
        html=html,
        attachments=[attachment],
    )


def withdrawn_email(db: Session, assignment: ProjectAssignments) -> tuple:
    values = email_values(db, assignment)
    subject = f"Project {values['project'].title}: task withdrawn"
    return subject, render_text("project_withdrawn", **values)


def mark_sending(db: Session, assignment_ids: list) -> None:
    db.query(ProjectAssignments).filter(
        ProjectAssignments.itid.in_(assignment_ids)
    ).update({"email_status": SENDING, "email_error": None}, synchronize_session=False)
    db.commit()


def _attachment(task: ProjectTasks) -> tuple | None:
    path = task_file_path(task)
    if path is None or not path.is_file():
        return None
    return (task.original_name, path.read_bytes(), task.content_type)


def send_emails_task(
    db: Session,
    kind: str,
    assignment_ids: list,
    admin_id: int | None = None,
) -> str:
    """Background task (app/tasks.py): one e-mail per assignment.

    kind "task": the task with the PDF attached; "withdrawn": the withdrawal.
    """

    rows = [get_assignment(db, item) for item in assignment_ids]
    rows = [row for row in rows if row is not None]
    batch = None
    sent, failed = 0, []
    with Mailer(get_settings()) as mailer:
        for row in rows:
            user = db.get(Users, row.user_id)
            subject = text = ""
            try:
                if kind == TASK_EMAIL:
                    subject, text, html = task_email(db, row)
                    attachment = _attachment(db.get(ProjectTasks, row.task_id))
                    if attachment is None:
                        error = "the PDF of the task is missing on the server"
                    else:
                        error = mailer.send(
                            user.email, subject, text, html, attachments=[attachment]
                        )
                else:
                    subject, text = withdrawn_email(db, row)
                    error = mailer.send(user.email, subject, text)
            except Exception:
                # one broken e-mail must not stop the others
                logger.exception("Project e-mail to %s failed", user.email)
                error = "not sent: see the log of the app"
            if kind == TASK_EMAIL:
                row.email_status = FAILED if error else SENT
                row.email_error = (error or None) and error[:300]
                if not error:
                    row.emailed_at = utc_now()
            if batch is None:
                batch = EmailBatch(
                    kind=EMAIL_KIND,
                    subject=f"{SUBJECT_PREFIX} {subject or 'Project e-mail'}",
                    body=text,
                    created_by=admin_id,
                )
                db.add(batch)
                db.flush()
            db.add(
                EmailBatchItem(
                    batch_id=batch.itid,
                    user_id=user.itid,
                    email=user.email,
                    status=FAILED if error else SENT,
                    error=(error or None) and error[:300],
                    sent_at=utc_now(),
                )
            )
            db.commit()
            if error:
                failed.append(user.email)
            else:
                sent += 1
    if batch is not None:
        batch.finished_at = utc_now()
        db.commit()
    message = f"Project e-mails: sent to {sent} students"
    if failed:
        message += f"; not sent to {len(failed)}: {', '.join(failed[:10])}"
    return message


# ---- export ----


def export_rows(db: Session, project: Projects) -> list[list]:
    task_titles = {task.itid: task.title for task in tasks(db, project)}
    rows = assignments(db, project)
    links = latest_links(db, [row.itid for row in rows])
    emails = {
        user.itid: user.email
        for user in db.query(Users).filter(
            Users.itid.in_({row.user_id for row in rows})
        )
    }
    result = [
        [
            "email",
            "task",
            "assigned_at",
            "repository",
            "repository_saved_at",
            "withdrawn_at",
            "withdraw_comment",
            "email_status",
        ]
    ]
    for row in rows:
        link = links.get(row.itid)
        result.append(
            [
                emails.get(row.user_id, ""),
                task_titles.get(row.task_id, ""),
                local_text(row.assigned_at),
                link.url if link else "",
                local_text(link.created_at) if link else "",
                local_text(row.withdrawn_at),
                row.withdraw_comment or "",
                row.email_status or "",
            ]
        )
    return result
