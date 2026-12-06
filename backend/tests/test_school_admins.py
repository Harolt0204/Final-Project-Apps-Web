"""School administrators (DEC-42): each one manages only their school.

World (see conftest): thesis t1 belongs to student s1, t2 to student s2.
Here s1, s3 and professor pA are in MATH; s2 and professor pB are in PHYS.
"admin.math" manages MATH; "admin" (no school) is general coordination.
"""

import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.models import Defense, DefenseModality, Room, School, User, UserRole
from tests.conftest import PASSWORD, login


@pytest.fixture
def schools(db, world):
    math = School(code="MATH", name="Mathematics")
    phys = School(code="PHYS", name="Physics")
    db.add_all([math, phys])
    db.flush()
    for key in ("s1", "s3"):
        world["students"][key].school_id = math.school_id
    world["students"]["s2"].school_id = phys.school_id
    world["profs"]["pA"].school_id = math.school_id
    world["profs"]["pB"].school_id = phys.school_id
    db.add(
        User(
            username="admin.math",
            password_hash=hash_password(PASSWORD),
            role=UserRole.ADMIN,
            school_id=math.school_id,
        )
    )
    db.commit()
    return {"math": math, "phys": phys}


@pytest.fixture
def math_admin(client, schools):
    return login(client, "admin.math")


@pytest.fixture
def general(client, world):
    return login(client, "admin")


def test_session_shows_the_school(client, math_admin):
    me = client.get("/api/auth/me", headers=math_admin).json()
    assert me["school"]["code"] == "MATH"
    assert me["display_name"] == "Administrator · MATH"


def test_sees_only_theses_of_its_school(client, math_admin, general, world):
    t1, t2 = world["t1"].thesis_id, world["t2"].thesis_id
    assert [t["thesis_id"] for t in client.get("/api/theses", headers=math_admin).json()] == [t1]
    assert client.get(f"/api/theses/{t1}", headers=math_admin).status_code == 200
    assert client.get(f"/api/theses/{t2}", headers=math_admin).status_code == 404
    # General coordination still sees everything.
    assert len(client.get("/api/theses", headers=general).json()) == 2


def test_cannot_act_on_another_schools_thesis(client, math_admin, world):
    t2 = world["t2"].thesis_id
    pc = world["profs"]["pC"].professor_id
    attempts = [
        ("put", f"/api/theses/{t2}/tutors/co-tutor", {"professor_id": pc}),
        ("delete", f"/api/theses/{t2}/tutors/tutor", None),
        ("put", f"/api/theses/{t2}/reviewers/{pc}", {"role": "Committee"}),
        ("delete", f"/api/theses/{t2}/reviewers/{pc}", None),
        ("post", f"/api/theses/{t2}/status", {"to_status": "TOPIC_APPROVED"}),
        (
            "post",
            f"/api/theses/{t2}/similarity-checks",
            {"similarity_percentage": "5", "tool": "T"},
        ),
        ("delete", f"/api/theses/{t2}/defense", None),
        ("patch", f"/api/theses/{t2}", {"title": "Another title here"}),
    ]
    for method, url, body in attempts:
        kwargs = {"json": body} if body is not None else {}
        r = getattr(client, method)(url, headers=math_admin, **kwargs)
        assert r.status_code == 404, (method, url, r.status_code)


def test_manages_its_own_thesis(client, math_admin, world):
    t1 = world["t1"].thesis_id
    pc = world["profs"]["pC"].professor_id
    approve = {"to_status": "TOPIC_APPROVED"}
    r = client.post(f"/api/theses/{t1}/status", headers=math_admin, json=approve)
    assert r.status_code == 200, r.text
    # Committees may include professors of any school.
    body = {"role": "Committee"}
    r = client.put(f"/api/theses/{t1}/reviewers/{pc}", headers=math_admin, json=body)
    assert r.status_code == 200, r.text


def test_registers_theses_only_for_its_students(client, math_admin, world):
    s2, s3 = world["students"]["s2"].student_id, world["students"]["s3"].student_id
    r = client.post(
        "/api/theses", headers=math_admin, json={"title": "Other school", "student_id": s2}
    )
    assert r.status_code == 422
    r = client.post(
        "/api/theses", headers=math_admin, json={"title": "Own school", "student_id": s3}
    )
    assert r.status_code == 201, r.text


def test_students_of_its_school_only(client, math_admin, schools, world):
    names = {s["first_name"] for s in client.get("/api/students", headers=math_admin).json()}
    assert names == {"s1", "s3"}
    s2 = world["students"]["s2"].student_id
    assert client.get(f"/api/students/{s2}", headers=math_admin).status_code == 404
    assert (
        client.patch(
            f"/api/students/{s2}", headers=math_admin, json={"phone": "0999999999"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/students/{s2}", headers=math_admin).status_code == 404

    new = {"first_name": "New", "last_name": "Student", "email": "new.student@yachaytech.edu.ec"}
    created = client.post("/api/students", headers=math_admin, json=new)
    assert created.status_code == 201, created.text
    assert created.json()["school"]["code"] == "MATH"  # placed in its school

    other = {
        **new,
        "email": "other.student@yachaytech.edu.ec",
        "school_id": schools["phys"].school_id,
    }
    assert client.post("/api/students", headers=math_admin, json=other).status_code == 403
    s1 = world["students"]["s1"].student_id
    move = {"school_id": schools["phys"].school_id}
    assert client.patch(f"/api/students/{s1}", headers=math_admin, json=move).status_code == 403


def test_reads_every_professor_but_edits_only_its_own(client, math_admin, schools, world):
    assert len(client.get("/api/professors", headers=math_admin).json()) == 3
    only_math = client.get(
        f"/api/professors?school_id={schools['math'].school_id}", headers=math_admin
    ).json()
    assert [p["first_name"] for p in only_math] == ["pA"]
    pa, pb = world["profs"]["pA"].professor_id, world["profs"]["pB"].professor_id
    assert (
        client.patch(
            f"/api/professors/{pb}", headers=math_admin, json={"first_name": "X"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/professors/{pa}", headers=math_admin, json={"first_name": "Ana"}
        ).status_code
        == 200
    )


def test_requirements_of_its_students_only(client, math_admin, world):
    s1, s2 = world["students"]["s1"].student_id, world["students"]["s2"].student_id
    assert client.get(f"/api/students/{s1}/requirements", headers=math_admin).status_code == 200
    assert client.get(f"/api/students/{s2}/requirements", headers=math_admin).status_code == 404
    body = {"status": "CERTIFIED"}
    assert (
        client.put(f"/api/students/{s2}/requirements/1", headers=math_admin, json=body).status_code
        == 404
    )
    assert (
        client.delete(f"/api/students/{s2}/requirements/1", headers=math_admin).status_code == 404
    )


def test_accounts_of_its_school_only(client, math_admin, general, schools, world):
    usernames = {u["username"] for u in client.get("/api/users", headers=math_admin).json()}
    # Itself, plus the accounts of MATH students and professors.
    assert usernames == {"admin.math", "s1", "s3", "pa"}

    s2_account = world["users"]["s2"].user_id
    assert (
        client.patch(
            f"/api/users/{s2_account}", headers=math_admin, json={"is_active": False}
        ).status_code
        == 404
    )
    new_admin = {"username": "boss", "password": PASSWORD, "role": "admin"}
    assert client.post("/api/users", headers=math_admin, json=new_admin).status_code == 403

    # Only general coordination creates administrators, including school ones.
    school_admin = {**new_admin, "username": "admin.phys", "school_id": schools["phys"].school_id}
    r = client.post("/api/users", headers=general, json=school_admin)
    assert r.status_code == 201, r.text
    assert r.json()["school"]["code"] == "PHYS"
    student_with_school = {
        "username": "x.y",
        "password": PASSWORD,
        "role": "student",
        "student_id": world["students"]["s3"].student_id,
        "school_id": schools["math"].school_id,
    }
    assert client.post("/api/users", headers=general, json=student_with_school).status_code == 422


def test_global_configuration_is_for_general_coordination(client, math_admin, general):
    attempts = [
        ("put", "/api/settings/similarity_max_percentage", {"value": "15"}),
        ("post", "/api/rooms", {"name": "Lab", "building": "B1"}),
        (
            "post",
            "/api/periods",
            {"name": "2027-I", "start_date": "2027-03-01", "end_date": "2027-07-31"},
        ),
        ("post", "/api/requirement-types", {"code": "NEW", "name": "New requirement"}),
        ("post", "/api/schools", {"code": "NEW", "name": "New school"}),
    ]
    for method, url, body in attempts:
        assert getattr(client, method)(url, headers=math_admin, json=body).status_code == 403, url
        assert getattr(client, method)(url, headers=general, json=body).status_code in (200, 201), (
            url
        )


def test_reports_cover_its_school(client, math_admin, general, db, world):
    assert client.get("/api/reports/overview", headers=math_admin).json()["total_theses"] == 1
    assert client.get("/api/reports/overview", headers=general).json()["total_theses"] == 2
    workload = client.get("/api/reports/tutor-workload", headers=math_admin).json()
    assert [row["full_name"] for row in workload] == ["pA Prof"]

    # Rooms are shared: other schools' bookings show up, without the thesis.
    room = Room(name="Aula", building="Main")
    db.add(room)
    db.flush()
    day = dt.date.today() + dt.timedelta(days=1)
    for thesis, hour in ((world["t1"], 9), (world["t2"], 11)):
        db.add(
            Defense(
                thesis_id=thesis.thesis_id,
                scheduled_at=dt.datetime.combine(day, dt.time(hour)),
                duration_minutes=60,
                modality=DefenseModality.IN_PERSON,
                room_id=room.room_id,
            )
        )
    db.commit()
    report = client.get(
        f"/api/reports/room-availability?date_from={day}&days=1", headers=math_admin
    ).json()
    bookings = report["rooms"][0]["days"][0]["bookings"]
    assert [(b["thesis_id"], b["thesis_title"]) for b in bookings] == [
        (world["t1"].thesis_id, "Thesis one"),
        (None, "Booked by another school"),
    ]
    calendar = client.get("/api/defenses", headers=math_admin).json()
    assert [d["thesis_id"] for d in calendar] == [world["t1"].thesis_id]


def test_db_rejects_a_school_on_non_admin_accounts(db, schools, world):
    world["users"]["s1"].school_id = schools["math"].school_id
    with pytest.raises(IntegrityError):
        db.commit()
