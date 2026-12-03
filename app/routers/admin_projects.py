"""Admin pages Projects: projects, milestones, task pool, applicants and assignments"""

import csv
import io
from datetime import datetime
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import Response

from app import notifications, projects
from app.admin_log import log_action
from app.config import PROJECT_TASK_MAX_MB
from app.emails import SUBJECT_PREFIX
from app.models import Projects, ProjectTasks, Users
from app.routers.admin_submissions import deadline_input, parse_deadline
from app.security import csrf_protect
from app.submissions import Upload, format_size
from app.tasks import enqueue
from app.timeutil import to_utc
from app.web import Page, flash, limit_upload, redirect, require_admin

router = APIRouter(
    prefix="/mtas-admin/projects",
    include_in_schema=False,
    dependencies=[Depends(require_admin)],
)

PAGE = "/mtas-admin/projects"
# paths of this router that cannot be the code of a project
RESERVED_CODES = {"edit", "delete", "tasks"}
# empty milestone rows on the edit page
NEW_MILESTONE_ROWS = 3

limit_task_size = limit_upload(lambda: projects.max_bytes())


def project_or_404(page: Page, code: str) -> Projects:
    project = projects.get_project(page.db, code)
    if project is None:
        raise HTTPException(status_code=404)
    return project


def task_or_404(page: Page, project: Projects, task_id) -> ProjectTasks:
    task = projects.get_task(page.db, task_id)
    if task is None or task.project_id != project.itid:
        raise HTTPException(status_code=404)
    return task


def detail_url(project: Projects, section: str = "") -> str:
    return f"{PAGE}/{project.code}" + (f"#{section}-section" if section else "")


# ---- list, edit, delete ----


@router.get("")
def projects_list(page: Page = Depends()):
    return page.render(
        "admin/projects.html",
        items=projects.list_projects(page.db),
        counts=projects.counts(page.db),
        enabled=page.visibility.get("projects", False),
    )


def project_values(page: Page, project: Projects | None) -> dict:
    rows = projects.milestones(page.db, project) if project else []
    return {
        "code": project.code if project else "",
        "title": project.title if project else "",
        "description": (project.description or "") if project else "",
        "application_deadline": deadline_input(
            project.application_deadline if project else None
        ),
        "submission_deadline": deadline_input(
            project.submission_deadline if project else None
        ),
        "visible": project.visible if project else False,
        "sort_order": str(project.sort_order) if project else "",
        "milestones": [
            {
                "title": row.title,
                "due": deadline_input(row.due_at),
                "description": row.description or "",
            }
            for row in rows
        ],
    }


def edit_form(
    page: Page,
    project: Projects | None,
    status_code: int = 200,
    error: str | None = None,
    values: dict | None = None,
):
    values = values or project_values(page, project)
    empty = {"title": "", "due": "", "description": ""}
    return page.render(
        "admin/project_edit.html",
        status_code=status_code,
        project=project,
        values=values,
        rows=values["milestones"] + [empty] * NEW_MILESTONE_ROWS,
        error=error,
    )


@router.get("/edit")
def project_edit_form(page: Page = Depends(), code: str | None = None):
    project = project_or_404(page, code) if code else None
    return edit_form(page, project)


@router.post("/edit", dependencies=[Depends(csrf_protect)])
async def project_save(request: Request, page: Page = Depends()):
    form = await request.form()
    original = str(form.get("original_code", ""))
    project = project_or_404(page, original) if original else None
    titles = [str(item).strip()[:200] for item in form.getlist("milestone_title")]
    dues = [str(item).strip() for item in form.getlist("milestone_due")]
    texts = [str(item).strip() for item in form.getlist("milestone_description")]
    values = {
        "code": project.code if project else str(form.get("code", "")).strip(),
        "title": str(form.get("title", "")).strip()[:200],
        "description": str(form.get("description", "")).strip(),
        "application_deadline": str(form.get("application_deadline", "")).strip(),
        "submission_deadline": str(form.get("submission_deadline", "")).strip(),
        "visible": form.get("visible") in ("on", "true", "1"),
        "sort_order": str(form.get("sort_order", "")).strip(),
        "milestones": [
            {"title": title, "due": due, "description": text}
            for title, due, text in zip(titles, dues, texts)
            if title or due or text
        ],
    }

    def invalid(message: str):
        return edit_form(page, project, 400, message, values)

    if project is None:
        if not projects.CODE_PATTERN.match(values["code"]) or (
            values["code"].lower() in RESERVED_CODES
        ):
            return invalid(
                "Enter a code of 1 to 20 letters, digits, '_' or '-', e.g. PRJ2026."
            )
        if projects.get_project(page.db, values["code"]):
            return invalid(f"The code {values['code']} already exists.")
    if not values["title"]:
        return invalid("Enter a title.")
    try:
        sort_order = int(values["sort_order"]) if values["sort_order"] else 0
    except ValueError:
        return invalid("Enter the order as a number.")
    try:
        application_deadline = to_utc(parse_deadline(values["application_deadline"]))
        submission_deadline = to_utc(parse_deadline(values["submission_deadline"]))
        milestone_rows = [
            (row, to_utc(parse_deadline(row["due"]))) for row in values["milestones"]
        ]
    except ValueError:
        return invalid("Enter the deadlines as date and time, e.g. 30.11.2026 23:59.")
    if any(not row["title"] for row, _due in milestone_rows):
        return invalid("Enter a title for each milestone.")

    was_visible = project is not None and project.visible
    if project is None:
        project = Projects(code=values["code"])
        page.db.add(project)
    project.title = values["title"]
    project.description = values["description"] or None
    project.application_deadline = application_deadline
    project.submission_deadline = submission_deadline
    project.visible = values["visible"]
    project.sort_order = sort_order
    page.db.flush()
    projects.replace_milestones(page.db, project, milestone_rows)
    message = f"Project {project.code} was saved."
    if not was_visible and notifications.project_shown(
        page.db, project, page.visibility.get("projects", False)
    ):
        message += (
            " A notification for the users waits at Notifications: show it there."
        )
    log_action(page.db, page.user, "project_saved", details=project.code)
    flash(page.request, message, "success")
    return redirect(detail_url(project))


@router.post("/delete", dependencies=[Depends(csrf_protect)])
def project_delete(page: Page = Depends(), code: str = Form("")):
    project = project_or_404(page, code)
    try:
        projects.delete_project(page.db, project)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(detail_url(project))
    log_action(page.db, page.user, "project_deleted", details=code)
    flash(page.request, f"Project {code} was deleted.", "success")
    return redirect(PAGE)


# ---- task pool ----


async def task_form(request: Request) -> dict:
    form = await request.form()
    item = form.get("file")
    upload = None
    if hasattr(item, "file") and item.filename:
        upload = Upload(filename=item.filename, file=item.file)
    return {
        "id": str(form.get("id", "")),
        "title": str(form.get("title", "")).strip()[:200],
        "description": str(form.get("description", "")).strip(),
        "upload": upload,
    }


@router.get("/tasks/file/{task_id}")
def task_file(task_id: int, page: Page = Depends()):
    task = projects.get_task(page.db, task_id)
    if task is None:
        raise HTTPException(status_code=404)
    return projects.task_response(task, inline=True)


@router.post(
    "/{code}/tasks/add",
    dependencies=[Depends(limit_task_size), Depends(csrf_protect)],
)
def task_add(code: str, page: Page = Depends(), form: dict = Depends(task_form)):
    project = project_or_404(page, code)
    if form["upload"] is None:
        flash(page.request, "Choose a PDF file.", "danger")
        return redirect(detail_url(project, "pool"))
    try:
        stored = projects.store_task_pdf(form["upload"])
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(detail_url(project, "pool"))
    task = projects.add_task(
        page.db, project, stored, form["title"], form["description"]
    )
    log_action(
        page.db,
        page.user,
        "project_task_added",
        details=f"{project.code}: {task.title} ({task.original_name})",
    )
    flash(page.request, f"Task added: {task.title}", "success")
    return redirect(detail_url(project, "pool"))


@router.post(
    "/{code}/tasks/edit",
    dependencies=[Depends(limit_task_size), Depends(csrf_protect)],
)
def task_edit(code: str, page: Page = Depends(), form: dict = Depends(task_form)):
    project = project_or_404(page, code)
    task = task_or_404(page, project, form["id"])
    if not form["title"]:
        flash(page.request, "Enter a title.", "danger")
        return redirect(detail_url(project, "pool"))
    if form["upload"] is not None:
        try:
            stored = projects.store_task_pdf(form["upload"])
        except projects.ProjectError as error:
            flash(page.request, str(error), "danger")
            return redirect(detail_url(project, "pool"))
        projects.replace_task_file(page.db, task, stored)
    task.title = form["title"]
    task.description = form["description"] or None
    page.db.commit()
    log_action(
        page.db,
        page.user,
        "project_task_changed",
        details=f"{project.code}: {task.title}"
        + (" (new file)" if form["upload"] else ""),
    )
    flash(page.request, f"Task saved: {task.title}", "success")
    return redirect(detail_url(project, "pool"))


@router.post("/{code}/tasks/archive", dependencies=[Depends(csrf_protect)])
def task_archive(
    code: str,
    page: Page = Depends(),
    id: str = Form(""),
    archived: bool = Form(False),
):
    project = project_or_404(page, code)
    task = task_or_404(page, project, id)
    task.archived = archived
    page.db.commit()
    log_action(
        page.db,
        page.user,
        "project_task_changed",
        details=f"{project.code}: {task.title} ({'archived' if archived else 'back in the pool'})",
    )
    flash(
        page.request,
        f"{'Archived' if archived else 'Back in the pool'}: {task.title}",
        "success",
    )
    return redirect(detail_url(project, "pool"))


@router.post("/{code}/tasks/delete", dependencies=[Depends(csrf_protect)])
def task_delete(code: str, page: Page = Depends(), id: str = Form("")):
    project = project_or_404(page, code)
    task = task_or_404(page, project, id)
    title = task.title
    try:
        projects.delete_task(page.db, task)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(detail_url(project, "pool"))
    log_action(
        page.db, page.user, "project_task_deleted", details=f"{project.code}: {title}"
    )
    flash(page.request, f"Task deleted: {title}", "success")
    return redirect(detail_url(project, "pool"))


# ---- detail: applicants and assignments ----


@router.get("/{code}/export")
def project_export(code: str, page: Page = Depends()):
    project = project_or_404(page, code)
    output = io.StringIO()
    csv.writer(output).writerows(projects.export_rows(page.db, project))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(
        output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="project-{project.code}-{stamp}.csv"'
        },
    )


@router.get("/{code}")
def project_detail(code: str, page: Page = Depends()):
    db = page.db
    project = project_or_404(page, code)
    pool = projects.tasks(db, project)
    rows = projects.assignments(db, project)
    users = {
        user.itid: user
        for user in db.query(Users).filter(Users.itid.in_({r.user_id for r in rows}))
    }
    applicants = projects.applications(db, project)
    users.update({user.itid: user for _row, user in applicants})
    active = [row for row in rows if row.withdrawn_at is None]
    active_of, holders = {}, {}
    for row in active:
        active_of.setdefault(row.user_id, []).append(row)
        holders[row.task_id] = holders.get(row.task_id, 0) + 1

    def applicant_order(entry):
        # first the applicants who wait for a task, then the others, then the cancelled
        application, _user = entry
        if application.status != projects.APPLIED:
            return 2
        return 1 if application.user_id in active_of else 0

    applicants.sort(key=applicant_order)
    links = projects.latest_links(db, [row.itid for row in rows])
    waiting = sum(1 for entry in applicants if applicant_order(entry) == 0)
    stats = [
        ("Applicants", sum(1 for entry in applicants if applicant_order(entry) < 2)),
        ("Waiting for a task", waiting),
        ("Tasks assigned", len(active)),
        ("Repository links", sum(1 for row in active if row.itid in links)),
        (
            "E-mails sent",
            f"{sum(1 for row in active if row.email_status == projects.SENT)} / {len(active)}",
        ),
    ]
    return page.render(
        "admin/project_detail.html",
        project=project,
        milestones=projects.milestones(db, project),
        pool=pool,
        task_of={task.itid: task for task in pool},
        assigned_tasks={row.task_id for row in rows},
        applicants=applicants,
        active=active,
        holders=holders,
        waiting=waiting,
        stats=stats,
        can_apply=projects.can_apply(project),
        withdrawn=[row for row in rows if row.withdrawn_at is not None],
        active_of=active_of,
        users=users,
        links=links,
        applied=projects.APPLIED,
        max_mb=PROJECT_TASK_MAX_MB,
        format_size=format_size,
        enabled=page.visibility.get("projects", False),
    )


@router.post("/{code}/applicants/add", dependencies=[Depends(csrf_protect)])
def applicant_add(code: str, page: Page = Depends(), email: str = Form("")):
    """The admin adds a user as applicant, e.g. after the application deadline"""

    project = project_or_404(page, code)
    try:
        user = projects.add_applicant(page.db, project, email)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(f"{detail_url(project)}#applicants-section")
    log_action(
        page.db,
        page.user,
        "project_applicant_added",
        user_id=user.itid,
        details=project.code,
    )
    flash(page.request, f"{user.email} is an applicant now.", "success")
    return redirect(f"{detail_url(project)}#applicants-section")


@router.post("/{code}/applicants/cancel", dependencies=[Depends(csrf_protect)])
def applicant_cancel(code: str, page: Page = Depends(), user_id: str = Form("")):
    project = project_or_404(page, code)
    row = (
        projects.application(page.db, project, int(user_id))
        if user_id.isdigit()
        else None
    )
    if row is None:
        raise HTTPException(status_code=404)
    user = page.db.get(Users, row.user_id)
    if projects.active_assignments(page.db, project, row.user_id):
        flash(page.request, f"{user.email} has a task. Withdraw it first.", "danger")
        return redirect(f"{detail_url(project)}#applicants-section")
    row.status = projects.CANCELLED
    page.db.commit()
    log_action(
        page.db,
        page.user,
        "project_applicant_cancelled",
        user_id=row.user_id,
        details=project.code,
    )
    flash(page.request, f"The application of {user.email} was cancelled.", "success")
    return redirect(f"{detail_url(project)}#applicants-section")


def email_url(project: Projects, ids: list) -> str:
    """The page with the e-mail of the task for these assignments"""

    return f"{PAGE}/{project.code}/email?" + urlencode([("id", item) for item in ids])


def applicant_or_404(page: Page, project: Projects, user_id) -> Users:
    """A user with an active application for the project"""

    row = (
        projects.application(page.db, project, int(user_id))
        if str(user_id).isdigit()
        else None
    )
    user = page.db.get(Users, row.user_id) if row is not None else None
    if row is None or row.status != projects.APPLIED or user is None or user.deleted:
        raise HTTPException(status_code=404)
    return user


def assign_url(project: Projects, user: Users) -> str:
    return f"{PAGE}/{project.code}/assign?user={user.itid}"


@router.get("/{code}/assign")
def project_assign_page(code: str, page: Page = Depends(), user: str = ""):
    """The task pool for one applicant: which tasks the student has, and assign one"""

    db = page.db
    project = project_or_404(page, code)
    student = applicant_or_404(page, project, user)
    own = {
        row.task_id: row
        for row in projects.active_assignments(db, project, student.itid)
    }
    holders = {}
    for row in projects.assignments(db, project):
        if row.withdrawn_at is None:
            holders[row.task_id] = holders.get(row.task_id, 0) + 1
    pool = projects.tasks(db, project)
    return page.render(
        "admin/project_assign.html",
        project=project,
        student=student,
        application=projects.application(db, project, student.itid),
        pool=[task for task in pool if not task.archived or task.itid in own],
        own=own,
        holders=holders,
        withdrawn=projects.withdrawn_assignments(db, project, student.itid),
        task_of={task.itid: task for task in pool},
        format_size=format_size,
    )


@router.post("/{code}/assign", dependencies=[Depends(csrf_protect)])
def project_assign(
    code: str,
    page: Page = Depends(),
    user_id: str = Form(""),
    task_id: str = Form(""),
    send_email: bool = Form(False),
):
    project = project_or_404(page, code)
    student = applicant_or_404(page, project, user_id)
    task = task_or_404(page, project, task_id)
    try:
        created, _skipped = projects.assign(
            page.db, project, task, [student.itid], page.user
        )
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(assign_url(project, student))
    if not created:
        flash(page.request, f"{student.email} has “{task.title}” already.", "info")
        return redirect(assign_url(project, student))
    log_action(
        page.db,
        page.user,
        "project_assigned",
        user_id=student.itid,
        details=f"{project.code}: {task.title}",
    )
    if send_email:
        flash(
            page.request,
            f"“{task.title}” was assigned to {student.email}. Check the e-mail with "
            "the task and send it.",
            "success",
        )
        return redirect(email_url(project, [created[0].itid]))
    flash(
        page.request,
        f"“{task.title}” was assigned to {student.email}. Send the e-mail with the "
        "task later in the list of the assigned tasks.",
        "success",
    )
    return redirect(detail_url(project, "assignments"))


@router.post("/{code}/withdraw", dependencies=[Depends(csrf_protect)])
def project_withdraw(
    code: str,
    background_tasks: BackgroundTasks,
    page: Page = Depends(),
    assignment_id: str = Form(""),
    comment: str = Form(""),
    notify: bool = Form(False),
    back: str = Form(""),
):
    project = project_or_404(page, code)
    row = projects.get_assignment(page.db, assignment_id)
    if row is None or row.project_id != project.itid:
        raise HTTPException(status_code=404)
    # from the page Assign of the student: back there
    back_url = (
        f"{PAGE}/{project.code}/assign?user={row.user_id}"
        if back == "assign"
        else detail_url(project, "assignments")
    )
    try:
        projects.withdraw(page.db, row, page.user, comment)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(back_url)
    task = page.db.get(ProjectTasks, row.task_id)
    log_action(
        page.db,
        page.user,
        "project_withdrawn",
        user_id=row.user_id,
        details=f"{project.code}: {task.title}: {row.withdraw_comment}",
    )
    message = f"“{task.title}” was withdrawn."
    if notify:
        enqueue(
            background_tasks,
            page.db,
            "project:email",
            projects.send_emails_task,
            projects.WITHDRAWN_EMAIL,
            [row.itid],
            page.user.itid,
            user_id=page.user.itid,
        )
        message += " The student gets an e-mail."
    flash(page.request, message, "success")
    return redirect(back_url)


def email_rows(page: Page, project: Projects, ids: list) -> list:
    """Active assignments of the project with these IDs, in the given order"""

    rows = []
    for item in dict.fromkeys(ids):
        row = projects.get_assignment(page.db, item)
        if row is not None and row.project_id == project.itid and not row.withdrawn_at:
            rows.append(row)
    return rows


@router.get("/{code}/email")
def project_email_page(
    code: str,
    page: Page = Depends(),
    id: list[int] = Query([]),
):
    """The e-mail with the task: edit it, send a test, then send it to the students"""

    project = project_or_404(page, code)
    rows = email_rows(page, project, id)
    if not rows:
        flash(page.request, "Choose the student on the page of the project.", "info")
        return redirect(detail_url(project, "assignments"))
    db = page.db
    preview = projects.task_email(db, rows[0])
    return page.render(
        "admin/project_email.html",
        project=project,
        recipients=[
            {
                "row": row,
                "user": db.get(Users, row.user_id),
                "task": db.get(ProjectTasks, row.task_id),
            }
            for row in rows
        ],
        subject=projects.task_subject(project),
        body=projects.task_body(db, project),
        default_subject=projects.default_task_subject(project),
        is_default=project.email_subject is None and project.email_body is None,
        placeholders=projects.PLACEHOLDERS,
        preview_subject=preview[0],
        preview_html=preview[2],
        subject_prefix=SUBJECT_PREFIX,
        format_size=format_size,
    )


@router.post("/{code}/email", dependencies=[Depends(csrf_protect)])
async def project_email(
    code: str,
    request: Request,
    background_tasks: BackgroundTasks,
    page: Page = Depends(),
):
    """Save, reset, test or send the e-mail with the task"""

    project = project_or_404(page, code)
    form = await request.form()
    action = form.get("action", "save")
    shown = [int(item) for item in form.getlist("shown") if str(item).isdigit()]
    chosen = [int(item) for item in form.getlist("id") if str(item).isdigit()]
    back = redirect(email_url(project, shown or chosen))
    if action == "reset":
        project.email_subject = project.email_body = None
        page.db.commit()
        flash(page.request, "The e-mail has the default text again.", "success")
        return back
    projects.save_task_email(
        page.db, project, str(form.get("subject", "")), str(form.get("body", ""))
    )
    if action == "save":
        flash(page.request, "The e-mail was saved.", "success")
        return back
    rows = email_rows(page, project, chosen)
    if not rows:
        flash(page.request, "Tick at least one student.", "danger")
        return back
    if action == "test":
        if projects.send_test_email(page.db, rows[0], page.user):
            student = page.db.get(Users, rows[0].user_id)
            flash(
                page.request,
                f"The test e-mail (as for {student.email}, with the PDF) was sent to "
                f"{page.user.email}. Check it, then send it to the students.",
                "success",
            )
        else:
            flash(
                page.request,
                "The test e-mail was not sent. Check the e-mail settings (MAIL_*), "
                "the log and that the PDF of the task is on the server.",
                "danger",
            )
        return back
    ids = [row.itid for row in rows]
    projects.mark_sending(page.db, ids)
    enqueue(
        background_tasks,
        page.db,
        "project:email",
        projects.send_emails_task,
        projects.TASK_EMAIL,
        ids,
        page.user.itid,
        user_id=page.user.itid,
    )
    log_action(
        page.db,
        page.user,
        "project_emailed",
        details=f"{project.code}: {len(ids)} e-mails with the task",
    )
    flash(
        page.request,
        f"{len(ids)} e-mails with the task are being sent. Reload the page to see "
        "the result.",
        "success",
    )
    return redirect(detail_url(project, "assignments"))
