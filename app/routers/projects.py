"""Page Projects of a logged-in user: apply, see the task, enter the repository link"""

from fastapi import APIRouter, Depends, Form, HTTPException

from app import projects
from app.models import Projects, ProjectTasks, Users
from app.security import csrf_protect
from app.timeutil import utc_now
from app.web import Page, flash, redirect, require_user

router = APIRouter(prefix="/projects", include_in_schema=False)

PAGE = "/projects"
# the link that a student typed, kept for the form after an error
DRAFT_KEY = "project_repo_draft"


def milestone_rows(rows: list, now) -> list:
    """Milestones with their state: past, next (the first one to come) or later"""

    result, found_next = [], False
    for row in rows:
        if row.due_at is not None and row.due_at < now:
            state = "past"
        elif not found_next and row.due_at is not None:
            state, found_next = "next", True
        else:
            state = "later"
        result.append(
            {"row": row, "state": state, "left": projects.time_left(row.due_at, now)}
        )
    return result


def progress(application, assignments: list, applied: str) -> int:
    """Steps done: 1 applied, 2 task assigned, 4 link saved (3 is solving the tasks)"""

    if assignments:
        return 4 if all(entry["link"] for entry in assignments) else 2
    return 1 if application is not None and application.status == applied else 0


def require_visible(page: Page = Depends()) -> None:
    """The admin switches the page on (Visibility: Projects)"""

    if not page.visibility.get("projects"):
        raise HTTPException(status_code=404)


def visible_project(page: Page, code: str) -> Projects:
    project = projects.get_project(page.db, code)
    if project is None or not project.visible:
        raise HTTPException(status_code=404)
    return project


def own_assignment(page: Page, user: Users, assignment_id: int):
    """An active assignment of the user in a visible project"""

    row = projects.get_assignment(page.db, assignment_id)
    if row is None or row.user_id != user.itid or row.withdrawn_at is not None:
        raise HTTPException(status_code=404)
    project = page.db.get(Projects, row.project_id)
    if project is None or not project.visible:
        raise HTTPException(status_code=404)
    return row


@router.get("", dependencies=[Depends(require_visible)])
def projects_page(page: Page = Depends(), user: Users = Depends(require_user)):
    db = page.db
    now = utc_now()
    drafts = page.request.session.pop(DRAFT_KEY, {})
    items = []
    for project in projects.list_projects(db, only_visible=True):
        active = projects.active_assignments(db, project, user.itid)
        links = projects.latest_links(db, [row.itid for row in active])
        application = projects.application(db, project, user.itid)
        entries = [
            {
                "row": row,
                "task": db.get(ProjectTasks, row.task_id),
                "link": links.get(row.itid),
                "draft": drafts.get(str(row.itid)),
            }
            for row in active
        ]
        items.append(
            {
                "project": project,
                "milestones": milestone_rows(projects.milestones(db, project), now),
                "application": application,
                "can_apply": projects.can_apply(project, now),
                "can_submit": projects.can_submit(project, now),
                "apply_left": projects.time_left(project.application_deadline, now),
                "submit_left": projects.time_left(project.submission_deadline, now),
                "progress": progress(application, entries, projects.APPLIED),
                "assignments": entries,
                "withdrawn": [
                    {"row": row, "task": db.get(ProjectTasks, row.task_id)}
                    for row in projects.withdrawn_assignments(db, project, user.itid)
                ],
            }
        )
    return page.render("projects.html", items=items, applied=projects.APPLIED)


@router.post(
    "/{code}/apply", dependencies=[Depends(require_visible), Depends(csrf_protect)]
)
def apply(
    code: str,
    page: Page = Depends(),
    user: Users = Depends(require_user),
    note: str = Form(""),
):
    project = visible_project(page, code)
    try:
        projects.apply(page.db, project, user, note)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(PAGE)
    flash(page.request, f"You applied for the project “{project.title}”.", "success")
    return redirect(PAGE)


@router.post(
    "/{code}/cancel", dependencies=[Depends(require_visible), Depends(csrf_protect)]
)
def cancel(code: str, page: Page = Depends(), user: Users = Depends(require_user)):
    project = visible_project(page, code)
    try:
        projects.cancel_application(page.db, project, user)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        return redirect(PAGE)
    flash(
        page.request,
        f"Your application for “{project.title}” was cancelled.",
        "success",
    )
    return redirect(PAGE)


@router.post(
    "/assignment/{assignment_id}/repo",
    dependencies=[Depends(require_visible), Depends(csrf_protect)],
)
def save_repo(
    assignment_id: int,
    page: Page = Depends(),
    user: Users = Depends(require_user),
    url: str = Form(""),
):
    row = own_assignment(page, user, assignment_id)
    try:
        saved = projects.save_repo_link(page.db, row, user, url)
    except projects.ProjectError as error:
        flash(page.request, str(error), "danger")
        page.request.session[DRAFT_KEY] = {str(row.itid): url[: projects.MAX_URL]}
        return redirect(f"{PAGE}#task-{row.itid}")
    if saved is None:
        flash(page.request, "The link did not change.", "info")
    else:
        flash(page.request, f"Saved: {saved.url}", "success")
    return redirect(f"{PAGE}#task-{row.itid}")


@router.get(
    "/assignment/{assignment_id}/task.pdf", dependencies=[Depends(require_visible)]
)
def task_pdf(
    assignment_id: int, page: Page = Depends(), user: Users = Depends(require_user)
):
    row = own_assignment(page, user, assignment_id)
    task = page.db.get(ProjectTasks, row.task_id)
    if task is None:
        raise HTTPException(status_code=404)
    return projects.task_response(task, inline=True)
