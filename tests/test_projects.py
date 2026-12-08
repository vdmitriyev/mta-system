"""Projects: applications, task pool, assignments, repository links and e-mails"""

from datetime import timedelta

import pytest

from app import emails, projects
from app.models import (
    AdminActions,
    EmailBatch,
    EmailBatchItem,
    ProjectAssignments,
    ProjectRepoLinks,
    Projects,
)
from app.timeutil import utc_now
from app.visibility import change_ui_visibility_settings
from tests.conftest import (
    ADMIN_EMAIL,
    STUDENT_EMAIL,
    add_user,
    csrf_token,
    login,
    post,
)
from tests.test_emails import FakeSMTP as BaseSMTP

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
OTHER_EMAIL = "olga.other@uni.example"


class FakeSMTP(BaseSMTP):
    instances = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        FakeSMTP.instances.append(self)

    def quit(self):
        self.calls.append("quit")


def add_project(db, code="PRJ", **values) -> Projects:
    values.setdefault("title", "Data project")
    values.setdefault("visible", True)
    values.setdefault("application_deadline", utc_now() + timedelta(days=7))
    project = Projects(code=code, **values)
    db.add(project)
    db.commit()
    return project


def add_task(client, code="PRJ", name="task.pdf", content=PDF, title="Task A"):
    return client.post(
        f"/mtas-admin/projects/{code}/tasks/add",
        data={"csrf_token": csrf_token(client, "/about"), "title": title},
        files={"file": (name, content, "application/pdf")},
        follow_redirects=False,
    )


@pytest.fixture
def page_on(db, client):
    change_ui_visibility_settings(db, "projects", True)


def switch_user(client, email, pin):
    client.cookies.clear()
    login(client, email=email, pin=pin)


# ---- repository links ----


@pytest.mark.parametrize(
    "text, expected",
    [
        ("https://github.com/ada/etl", "https://github.com/ada/etl"),
        ("https://GitHub.com/ada/etl.git", "https://github.com/ada/etl"),
        ("https://gitlab.com/group/sub/repo/", "https://gitlab.com/group/sub/repo"),
        (
            "https://gitlab.uni-example.de/ada/etl",
            "https://gitlab.uni-example.de/ada/etl",
        ),
        (
            "https://gitlab.cs.uni.example.org:8443/a/b",
            "https://gitlab.cs.uni.example.org:8443/a/b",
        ),
    ],
)
def test_repo_links_that_are_accepted(text, expected):
    assert projects.check_repo_url(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "http://github.com/ada/etl",
        "https://bitbucket.org/ada/etl",
        "https://notgitlab.com/ada/etl",
        "https://gitlab.example/ada/etl",
        "https://evil.com/gitlab.com/ada/etl",
        "https://user:secret@github.com/ada/etl",
        "https://github.com/ada",
        "https://github.com/ada/etl?tab=readme",
        "https://github.com/ada/etl#readme",
        "https://github.com/ada/<script>",
        "https://github.com/" + "a" * 300,
    ],
)
def test_repo_links_that_are_refused(text):
    with pytest.raises(projects.ProjectError):
        projects.check_repo_url(text)


# ---- the page of the students ----


def test_page_is_hidden_until_switched_on(student_client):
    assert student_client.get("/projects").status_code == 404


def test_student_applies_and_cancels(student_client, db, page_on, student):
    project = add_project(db, description="We meet **weekly**.")
    db.add(
        projects.ProjectMilestones(
            project_id=project.itid,
            title="Kick-off",
            due_at=utc_now() + timedelta(days=1),
            sort_order=1,
        )
    )
    db.commit()
    page = student_client.get("/projects").text
    assert "<strong>weekly</strong>" in page and "Kick-off" in page
    assert "Apply" in page

    response = post(student_client, "/projects/PRJ/apply", {"note": "With Olga"})
    assert response.status_code == 303
    row = projects.application(db, project, student.itid)
    assert (row.status, row.note) == ("applied", "With Olga")
    assert "Cancel the application" in student_client.get("/projects").text

    post(student_client, "/projects/PRJ/cancel")
    db.expire_all()
    assert projects.application(db, project, student.itid).status == "cancelled"


def test_no_application_after_the_deadline(student_client, db, page_on, student):
    project = add_project(db, application_deadline=utc_now() - timedelta(minutes=1))
    assert "deadline has passed" in student_client.get("/projects").text
    post(student_client, "/projects/PRJ/apply")
    assert projects.application(db, project, student.itid) is None


def test_hidden_project_is_not_shown(student_client, db, page_on):
    add_project(db, visible=False)
    assert "Data project" not in student_client.get("/projects").text
    assert post(student_client, "/projects/PRJ/apply").status_code == 404


# ---- admin: task pool and assignments ----


def test_admin_adds_only_pdf_tasks(admin_client, db, settings):
    project = add_project(db)
    assert add_task(admin_client).status_code == 303
    add_task(admin_client, name="notes.txt", content=b"text", title="Text")
    add_task(admin_client, name="fake.pdf", content=b"not a pdf", title="Fake")
    pool = projects.tasks(db, project)
    assert [task.title for task in pool] == ["Task A"]
    assert (settings.student_projects_dir / pool[0].stored_name).read_bytes() == PDF


def test_student_pages_are_for_users_only(client, db, page_on):
    add_project(db)
    response = client.get("/projects", follow_redirects=False)
    assert response.status_code == 303


def assigned_setup(client, db, student, admin):
    """The student and Olga applied; the admin assigns Task A to both"""

    project = add_project(db, submission_deadline=utc_now() + timedelta(days=30))
    other = add_user(db, email=OTHER_EMAIL, pin="5555", number=3)
    for user in (student, other):
        projects.apply(db, project, user, "")
    login(client, email=ADMIN_EMAIL, pin="9999")
    add_task(client)
    task = projects.tasks(db, project)[0]
    for user in (student, other):
        response = post(
            client,
            "/mtas-admin/projects/PRJ/assign",
            {"task_id": task.itid, "user_id": user.itid},
        )
        assert response.status_code == 303
    return project, task, other


def test_admin_assigns_a_task_to_several_students(client, db, page_on, student, admin):
    project, task, other = assigned_setup(client, db, student, admin)
    rows = projects.assignments(db, project)
    assert {row.user_id for row in rows} == {student.itid, other.itid}
    # a second time: nobody gets the task twice
    response = post(
        client,
        "/mtas-admin/projects/PRJ/assign",
        {"task_id": task.itid, "user_id": student.itid},
    )
    assert response.headers["location"].endswith(f"/assign?user={student.itid}")
    assert len(projects.assignments(db, project)) == 2
    detail = client.get("/mtas-admin/projects/PRJ").text
    assert STUDENT_EMAIL in detail and OTHER_EMAIL in detail
    assert db.query(AdminActions).filter_by(action="project_assigned").count() == 2


def test_only_applicants_get_a_task(admin_client, db, student):
    project = add_project(db)
    add_task(admin_client)
    task = projects.tasks(db, project)[0]
    response = post(
        admin_client,
        "/mtas-admin/projects/PRJ/assign",
        {"task_id": task.itid, "user_id": student.itid},
    )
    assert response.status_code == 404
    assert (
        admin_client.get(
            f"/mtas-admin/projects/PRJ/assign?user={student.itid}"
        ).status_code
        == 404
    )
    assert projects.assignments(db, project) == []


def test_student_sees_only_the_own_task(client, db, page_on, student, admin):
    project, task, other = assigned_setup(client, db, student, admin)
    own = projects.active_assignments(db, project, student.itid)[0]
    foreign = projects.active_assignments(db, project, other.itid)[0]

    switch_user(client, STUDENT_EMAIL, "1234")
    page = client.get("/projects").text
    assert "Your task" in page and "<strong>Task A</strong>" in page
    assert "Your submission" in page and "not submitted yet" in page
    response = client.get(f"/projects/assignment/{own.itid}/task.pdf")
    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-disposition"].startswith("inline")
    assert (
        client.get(f"/projects/assignment/{foreign.itid}/task.pdf").status_code == 404
    )
    # with a task, the student cannot cancel the application
    post(client, "/projects/PRJ/cancel")
    assert projects.application(db, project, student.itid).status == "applied"


def test_withdraw_needs_a_comment(client, db, page_on, student, admin):
    project, task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    post(client, "/mtas-admin/projects/PRJ/withdraw", {"assignment_id": row.itid})
    db.expire_all()
    assert db.get(ProjectAssignments, row.itid).withdrawn_at is None

    post(
        client,
        "/mtas-admin/projects/PRJ/withdraw",
        {"assignment_id": row.itid, "comment": "Team changed"},
    )
    db.expire_all()
    assert db.get(ProjectAssignments, row.itid).withdraw_comment == "Team changed"
    # the task is archived-safe: it was assigned, so it cannot be deleted
    post(client, "/mtas-admin/projects/PRJ/tasks/delete", {"id": task.itid})
    assert projects.get_task(db, task.itid) is not None

    switch_user(client, STUDENT_EMAIL, "1234")
    page = client.get("/projects").text
    assert "Your task" not in page
    assert "was withdrawn" in page and "Team changed" in page
    assert client.get(f"/projects/assignment/{row.itid}/task.pdf").status_code == 404


def test_repo_link_until_the_submission_deadline(client, db, page_on, student, admin):
    project, _task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    switch_user(client, STUDENT_EMAIL, "1234")
    path = f"/projects/assignment/{row.itid}/repo"

    post(client, path, {"url": "https://gitlab.uni-example.de/sam/etl.git"})
    post(client, path, {"url": "https://bitbucket.org/sam/etl"})
    post(client, path, {"url": "https://github.com/sam/etl"})
    links = projects.link_history(db, row.itid)
    assert [link.url for link in links] == [
        "https://github.com/sam/etl",
        "https://gitlab.uni-example.de/sam/etl",
    ]
    page = client.get("/projects").text
    assert "submitted</span>" in page and "Save the new link" in page

    project.submission_deadline = utc_now() - timedelta(minutes=1)
    db.commit()
    post(client, path, {"url": "https://github.com/sam/late"})
    assert db.query(ProjectRepoLinks).count() == 2
    assert "deadline has passed" in client.get("/projects").text


def test_other_students_cannot_save_a_link(client, db, page_on, student, admin):
    project, _task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    switch_user(client, OTHER_EMAIL, "5555")
    response = post(
        client,
        f"/projects/assignment/{row.itid}/repo",
        {"url": "https://github.com/olga/etl"},
    )
    assert response.status_code == 404


def test_email_with_the_task_attached(client, db, page_on, student, admin, monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(emails.smtplib, "SMTP", FakeSMTP)
    project, _task, other = assigned_setup(client, db, student, admin)
    db.add(
        projects.ProjectMilestones(
            project_id=project.itid, title="Demo day", sort_order=1
        )
    )
    db.commit()
    row = projects.active_assignments(db, project, student.itid)[0]

    # the page shows the default text with the placeholders and a preview
    page = client.get(f"/mtas-admin/projects/PRJ/email?id={row.itid}").text
    assert "{task}" in page and "Demo day" in page
    assert "<strong>Task A</strong>" in page
    recipients = page[page.index("2. Send to the students") :]
    assert STUDENT_EMAIL in recipients and OTHER_EMAIL not in recipients

    # edit and send a test: the admin gets the e-mail of the student, with the PDF
    body = "Your task: **{task}** ({file}). Welcome on board"
    post(
        client,
        "/mtas-admin/projects/PRJ/email",
        {
            "action": "test",
            "shown": [row.itid],
            "id": [row.itid],
            "subject": "Your task {task}",
            "body": body,
        },
    )
    db.expire_all()
    assert project.email_body == body
    sent = [message for smtp in FakeSMTP.instances for message in smtp.sent]
    assert [message["To"] for message in sent] == [ADMIN_EMAIL]
    assert sent[0]["Subject"] == "[MTA-SYSTEM] [Test] Your task Task A"
    assert db.get(ProjectAssignments, row.itid).email_status is None

    # send to the student
    post(
        client,
        "/mtas-admin/projects/PRJ/email",
        {
            "action": "send",
            "shown": [row.itid],
            "id": [row.itid],
            "subject": "Your task {task}",
            "body": body,
        },
    )
    sent = [message for smtp in FakeSMTP.instances for message in smtp.sent]
    message = sent[-1]
    assert message["To"] == STUDENT_EMAIL
    text = message.get_body(("plain",)).get_content()
    assert text.startswith("Dear student,")
    assert "Your task: **Task A** (task.pdf). Welcome on board" in text
    assert "<strong>Task A</strong>" in message.get_body(("html",)).get_content()
    attachments = list(message.iter_attachments())
    assert [part.get_filename() for part in attachments] == ["task.pdf"]
    assert attachments[0].get_content() == PDF

    db.expire_all()
    assert db.get(ProjectAssignments, row.itid).email_status == "sent"
    batch = db.query(EmailBatch).one()
    assert batch.kind == "project" and batch.finished_at is not None
    assert db.query(EmailBatchItem).filter_by(batch_id=batch.itid).count() == 1

    # the next student: the saved text is used
    other_row = projects.active_assignments(db, project, other.itid)[0]
    page = client.get(f"/mtas-admin/projects/PRJ/email?id={other_row.itid}").text
    assert OTHER_EMAIL in page and "Welcome on board" in page
    post(
        client,
        "/mtas-admin/projects/PRJ/email",
        {"action": "send", "id": [other_row.itid], "subject": "", "body": body},
    )
    sent = [message for smtp in FakeSMTP.instances for message in smtp.sent]
    assert sent[-1]["To"] == OTHER_EMAIL
    assert sent[-1]["Subject"] == "[MTA-SYSTEM] Project Data project: your task"
    db.expire_all()
    assert all(row.email_status == "sent" for row in projects.assignments(db, project))
    assert "project" in client.get("/mtas-admin/notifications/emails").text


def test_email_page_save_reset_and_choice(client, db, page_on, student, admin):
    project, _task, other = assigned_setup(client, db, student, admin)
    ids = [row.itid for row in projects.assignments(db, project)]
    form = {"shown": ids, "id": ids, "subject": "Hello", "body": "Changed"}
    response = post(
        client, "/mtas-admin/projects/PRJ/email", {**form, "action": "save"}
    )
    assert response.headers["location"].endswith(f"email?id={ids[0]}&id={ids[1]}")
    db.expire_all()
    assert (project.email_subject, project.email_body) == ("Hello", "Changed")
    assert "Default text" in client.get(response.headers["location"]).text

    post(client, "/mtas-admin/projects/PRJ/email", {**form, "action": "reset"})
    db.expire_all()
    assert (project.email_subject, project.email_body) == (None, None)

    # nobody ticked: nothing is sent
    response = post(
        client,
        "/mtas-admin/projects/PRJ/email",
        {"action": "send", "shown": ids, "subject": "", "body": ""},
    )
    assert "/email?" in response.headers["location"]
    assert all(row.email_status is None for row in projects.assignments(db, project))
    # assignments of another project or unknown IDs: back to the project
    response = client.get(
        "/mtas-admin/projects/PRJ/email?id=999", follow_redirects=False
    )
    assert response.headers["location"].endswith("#assignments-section")


def test_withdraw_email(client, db, page_on, student, admin, monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(emails.smtplib, "SMTP", FakeSMTP)
    project, _task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    post(
        client,
        "/mtas-admin/projects/PRJ/withdraw",
        {"assignment_id": row.itid, "comment": "Wrong group", "notify": "true"},
    )
    sent = [message for smtp in FakeSMTP.instances for message in smtp.sent]
    assert len(sent) == 1
    assert "Wrong group" in sent[0].get_content()
    assert list(sent[0].iter_attachments()) == []


# ---- admin: projects ----


def test_admin_creates_a_project_with_milestones(admin_client, db):
    response = post(
        admin_client,
        "/mtas-admin/projects/edit",
        {
            "code": "PRJ26",
            "title": "Project 2026",
            "description": "How it works",
            "application_deadline": "15.01.2027",
            "submission_deadline": "31.03.2027 12:00",
            "visible": "on",
            "milestone_title": ["Kick-off", "", "Final talk"],
            "milestone_due": ["20.01.2027 10:00", "", ""],
            "milestone_description": ["Room A", "", ""],
        },
    )
    assert response.status_code == 303
    project = projects.get_project(db, "PRJ26")
    assert project.application_deadline.strftime("%d.%m.%Y %H:%M") == "15.01.2027 23:59"
    rows = projects.milestones(db, project)
    assert [(row.title, row.description) for row in rows] == [
        ("Kick-off", "Room A"),
        ("Final talk", None),
    ]
    listing = admin_client.get("/mtas-admin/projects").text
    assert "Project 2026" in listing
    assert 'data-href="/mtas-admin/projects/PRJ26"' in listing


@pytest.mark.parametrize(
    "values, message",
    [
        ({"code": "edit", "title": "X"}, "Enter a code"),
        ({"code": "P1", "title": ""}, "Enter a title"),
        ({"code": "P1", "title": "X", "application_deadline": "soon"}, "deadlines"),
        (
            {
                "code": "P1",
                "title": "X",
                "milestone_title": [""],
                "milestone_due": ["1.1.2027"],
                "milestone_description": [""],
            },
            "title for each milestone",
        ),
    ],
)
def test_project_form_errors(admin_client, db, values, message):
    response = post(admin_client, "/mtas-admin/projects/edit", values)
    assert response.status_code == 400
    assert message in response.text
    assert projects.list_projects(db) == []


def test_project_with_assignments_cannot_be_deleted(
    client, db, page_on, student, admin, settings
):
    project, task, _other = assigned_setup(client, db, student, admin)
    post(client, "/mtas-admin/projects/delete", {"code": "PRJ"})
    assert projects.get_project(db, "PRJ") is not None

    empty = add_project(db, code="EMPTY")
    add_task(client, code="EMPTY")
    stored = projects.tasks(db, empty)[0].stored_name
    post(client, "/mtas-admin/projects/delete", {"code": "EMPTY"})
    db.expire_all()
    assert projects.get_project(db, "EMPTY") is None
    assert not (settings.student_projects_dir / stored).exists()


def test_export_csv(client, db, page_on, student, admin):
    assigned_setup(client, db, student, admin)
    response = client.get("/mtas-admin/projects/PRJ/export")
    assert response.status_code == 200
    lines = response.text.strip().splitlines()
    assert lines[0].startswith("email,task,assigned_at,repository")
    assert len(lines) == 3


def test_admin_pages_need_an_admin(student_client, db):
    add_project(db)
    assert student_client.get("/mtas-admin/projects").status_code == 403
    assert student_client.get("/mtas-admin/projects/PRJ").status_code == 403


# ---- handling added later: time left, late applicants, e-mail on assign ----


@pytest.mark.parametrize(
    "delta, text",
    [
        (timedelta(days=3, hours=2), "3 days left"),
        (timedelta(days=1), "1 day left"),
        (timedelta(hours=5), "5 hours left"),
        (timedelta(minutes=1, seconds=5), "1 minute left"),
        (timedelta(seconds=20), "less than a minute left"),
        (timedelta(seconds=-1), "passed"),
    ],
)
def test_time_left(delta, text):
    now = utc_now()
    assert projects.time_left(now + delta, now) == text
    assert projects.time_left(None, now) == ""


def test_admin_adds_a_late_applicant(admin_client, db, student):
    project = add_project(db, application_deadline=utc_now() - timedelta(days=1))
    response = post(
        admin_client,
        "/mtas-admin/projects/PRJ/applicants/add",
        {"email": STUDENT_EMAIL.upper()},
    )
    assert response.status_code == 303
    assert projects.application(db, project, student.itid).status == "applied"
    # twice, or an unknown user: refused
    path = "/mtas-admin/projects/PRJ/applicants/add"
    post(admin_client, path, {"email": STUDENT_EMAIL})
    assert "has applied already" in admin_client.get("/mtas-admin/projects/PRJ").text
    post(admin_client, path, {"email": "x@y.z"})
    assert "There is no user" in admin_client.get("/mtas-admin/projects/PRJ").text
    assert len(projects.applications(db, project)) == 1


def test_admin_cancels_an_application_without_a_task(
    client, db, page_on, student, admin
):
    project, _task, other = assigned_setup(client, db, student, admin)
    third = add_user(db, email="tim.third@uni.example", pin="7777", number=4)
    projects.apply(db, project, third, "")
    post(client, "/mtas-admin/projects/PRJ/applicants/cancel", {"user_id": third.itid})
    post(client, "/mtas-admin/projects/PRJ/applicants/cancel", {"user_id": other.itid})
    db.expire_all()
    assert projects.application(db, project, third.itid).status == "cancelled"
    # Olga has a task: the application stays
    assert projects.application(db, project, other.itid).status == "applied"


def test_assign_opens_the_email_page(admin_client, db, student, admin):
    project = add_project(db)
    projects.apply(db, project, student, "")
    add_task(admin_client)
    task = projects.tasks(db, project)[0]
    response = post(
        admin_client,
        "/mtas-admin/projects/PRJ/assign",
        {"task_id": task.itid, "user_id": student.itid, "send_email": "true"},
    )
    row = projects.assignments(db, project)[0]
    assert (
        response.headers["location"] == f"/mtas-admin/projects/PRJ/email?id={row.itid}"
    )
    # nothing is sent before the admin confirms on that page
    assert row.email_status is None


def test_assign_page_lists_the_pool_with_the_state(client, db, page_on, student, admin):
    project, task, _other = assigned_setup(client, db, student, admin)
    add_task(client, name="b.pdf", title="Task B")
    page = client.get(f"/mtas-admin/projects/PRJ/assign?user={student.itid}").text
    table = page[page.index('id="assign-tasks"') :]
    assert "Task A" in table and "Task B" in table
    assert table.count(">assigned</span>") == 1
    assert table.count(">not assigned</span>") == 1
    # only the task that the student does not have can be assigned
    task_b = [item for item in projects.tasks(db, project) if item.title == "Task B"][0]
    assert f'name="task_id" value="{task_b.itid}"' in table
    assert f'name="task_id" value="{task.itid}"' not in table

    # without the tick: back to the project, no e-mail page
    response = post(
        client,
        "/mtas-admin/projects/PRJ/assign",
        {"task_id": task_b.itid, "user_id": student.itid},
    )
    assert response.headers["location"].endswith("#assignments-section")
    assert len(projects.active_assignments(db, project, student.itid)) == 2


def test_assign_needs_a_task_of_the_project(admin_client, db, student):
    project = add_project(db)
    projects.apply(db, project, student, "")
    response = post(
        admin_client, "/mtas-admin/projects/PRJ/assign", {"user_id": student.itid}
    )
    assert response.status_code == 404
    assert projects.assignments(db, project) == []


def test_project_page_has_assign_buttons_and_add_form_below(
    client, db, page_on, student, admin
):
    assigned_setup(client, db, student, admin)
    page = client.get("/mtas-admin/projects/PRJ").text
    assert f'/assign?user={student.itid}"' in page
    assert page.index('id="applicants"') < page.index("Add as applicant")
    assert "email?missing" not in page and "Tick all" not in page


def test_detail_page_lists_waiting_applicants_first(
    client, db, page_on, student, admin
):
    project, _task, _other = assigned_setup(client, db, student, admin)
    waiting = add_user(db, email="wanda.waiting@uni.example", pin="8888", number=4)
    projects.apply(db, project, waiting, "")
    page = client.get("/mtas-admin/projects/PRJ").text
    table = page[page.index('id="applicants"') :]
    assert table.index("wanda.waiting@") < table.index(STUDENT_EMAIL)
    assert f"<td>{waiting.itid}</td>\n            <td>wanda.waiting@" in table
    assert "1 waiting" in page
    assert "Waiting for a task" in page


def test_refused_link_stays_in_the_form(client, db, page_on, student, admin):
    project, _task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    switch_user(client, STUDENT_EMAIL, "1234")
    response = post(
        client,
        f"/projects/assignment/{row.itid}/repo",
        {"url": "https://bitbucket.org/sam/etl"},
    )
    assert response.headers["location"].endswith(f"#task-{row.itid}")
    page = client.get("/projects").text
    assert 'value="https://bitbucket.org/sam/etl"' in page
    # only once: the next page shows the saved state again
    assert "bitbucket" not in client.get("/projects").text


def test_student_sees_progress_and_milestone_states(
    client, db, page_on, student, admin
):
    project, _task, _other = assigned_setup(client, db, student, admin)
    for title, days in (("Kick-off", -2), ("Interim talk", 5), ("Final talk", 20)):
        db.add(
            projects.ProjectMilestones(
                project_id=project.itid,
                title=title,
                due_at=utc_now() + timedelta(days=days),
                sort_order=1,
            )
        )
    db.commit()
    switch_user(client, STUDENT_EMAIL, "1234")
    page = client.get("/projects").text
    assert "task assigned: enter the link" in page
    assert 'class="milestone past"' in page and 'class="milestone next"' in page
    assert "next · 4 days left" in page or "next · 5 days left" in page


def test_withdraw_from_the_assign_page(client, db, page_on, student, admin):
    project, task, _other = assigned_setup(client, db, student, admin)
    row = projects.active_assignments(db, project, student.itid)[0]
    page = client.get(f"/mtas-admin/projects/PRJ/assign?user={student.itid}").text
    assert f'id="withdraw-{row.itid}"' in page and "Withdraw the task" in page

    response = post(
        client,
        "/mtas-admin/projects/PRJ/withdraw",
        {"assignment_id": row.itid, "comment": "Other topic", "back": "assign"},
    )
    assert response.headers["location"].endswith(f"/assign?user={student.itid}")
    assert projects.active_assignments(db, project, student.itid) == []
    # the task can be assigned again
    page = client.get(f"/mtas-admin/projects/PRJ/assign?user={student.itid}").text
    assert f'name="task_id" value="{task.itid}"' in page
    assert "Other topic" in page
