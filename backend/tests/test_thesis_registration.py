"""Sprint 2: thesis registration (FR-03) and tutor assignment (FR-04, DEC-03)."""

import datetime as dt

import pytest

from app.models import AcademicPeriod, School, ThesisStatus
from tests.conftest import login

ADMIN = "admin"
TOPIC = {"title": "Quantum walks on graphs", "abstract": "An abstract."}


@pytest.fixture
def admin(client, world):
    return login(client, ADMIN)


@pytest.fixture
def current_period(db):
    today = dt.date.today()
    period = AcademicPeriod(
        name="Current",
        start_date=today - dt.timedelta(days=30),
        end_date=today + dt.timedelta(days=30),
    )
    db.add(period)
    db.commit()
    return period


# ---------------------------------------------------------------------- registration


@pytest.fixture
def tutor_schools(db, world):
    math = School(code="MATH", name="Mathematics")
    physics = School(code="PHYS", name="Physics")
    world["students"]["s3"].school = math
    world["profs"]["pA"].school = math
    world["profs"]["pC"].school = math
    world["profs"]["pB"].school = physics
    db.commit()


def test_student_sees_only_tutor_names_from_own_school(client, world, tutor_schools):
    path = "/api/theses/tutor-options"
    response = client.get(path, headers=login(client, "s3"))
    assert response.status_code == 200
    assert response.json() == [
        {"professor_id": world["profs"][key].professor_id, "full_name": f"{key} Prof"}
        for key in ("pA", "pC")
    ]
    assert client.get(path, headers=login(client, "pA")).status_code == 403


def test_student_without_school_gets_help(client, world):
    headers = login(client, "s3")
    response = client.get("/api/theses/tutor-options", headers=headers)
    assert response.status_code == 422
    assert "no school assigned" in response.json()["detail"]
    topic = {**TOPIC, "tutor_professor_id": world["profs"]["pA"].professor_id}
    assert client.post("/api/theses", headers=headers, json=topic).status_code == 422


def test_student_cannot_register_with_an_ineligible_tutor(client, world, tutor_schools):
    headers = login(client, "s3")
    assert client.post("/api/theses", headers=headers, json=TOPIC).status_code == 422
    topic = {**TOPIC, "tutor_professor_id": world["profs"]["pB"].professor_id}
    assert client.post("/api/theses", headers=headers, json=topic).status_code == 422
    assert client.get("/api/theses", headers=headers).json() == []


def test_student_registers_own_thesis(client, world, current_period, tutor_schools):
    headers = login(client, "s3")
    tutor_id = world["profs"]["pC"].professor_id
    topic = {**TOPIC, "tutor_professor_id": tutor_id}
    r = client.post("/api/theses", headers=headers, json=topic)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "PROPOSED"
    assert body["student"]["full_name"] == "s3 Student"
    assert body["tutors"][0]["role"] == "Tutor"
    assert body["tutors"][0]["professor"]["professor_id"] == tutor_id
    assert [p["name"] for p in body["periods"]] == ["Current"]
    assert body["status_history"][0]["to_status"] == "PROPOSED"
    assert body["status_history"][0]["changed_by_name"] == "s3 Student"

    # Only one thesis per student.
    assert client.post("/api/theses", headers=headers, json=topic).status_code == 409

    professor_theses = client.get("/api/theses", headers=login(client, "pC")).json()
    assert [(entry["thesis_id"], entry["my_roles"]) for entry in professor_theses] == [
        (body["thesis_id"], ["Tutor"])
    ]


def test_student_cannot_register_for_someone_else(client, world):
    headers = login(client, "s3")
    other = world["students"]["s1"].student_id
    r = client.post("/api/theses", headers=headers, json={**TOPIC, "student_id": other})
    assert r.status_code == 403


def test_professor_cannot_register(client, world):
    headers = login(client, "pC")
    assert client.post("/api/theses", headers=headers, json=TOPIC).status_code == 403


def test_admin_registers_for_a_student(client, admin, world):
    assert client.post("/api/theses", headers=admin, json=TOPIC).status_code == 422
    s3 = world["students"]["s3"].student_id
    r = client.post("/api/theses", headers=admin, json={**TOPIC, "student_id": s3})
    assert r.status_code == 201
    assert r.json()["status_history"][0]["changed_by_name"] == "Administrator"


def test_short_title_is_rejected(client, world):
    headers = login(client, "s3")
    assert client.post("/api/theses", headers=headers, json={"title": "abc"}).status_code == 422


def test_student_edits_topic_only_while_proposed(client, db, world):
    headers = login(client, "s1")
    t1 = world["t1"]
    r = client.patch(f"/api/theses/{t1.thesis_id}", headers=headers, json={"title": "New title"})
    assert r.status_code == 200
    assert r.json()["title"] == "New title"

    # Another student's thesis is invisible.
    t2 = world["t2"].thesis_id
    assert client.patch(f"/api/theses/{t2}", headers=headers, json=TOPIC).status_code == 404

    t1.status = ThesisStatus.THESIS_I
    db.commit()
    r = client.patch(f"/api/theses/{t1.thesis_id}", headers=headers, json={"title": "Later"})
    assert r.status_code == 409


# -------------------------------------------------------------------- tutor assignment


def put_tutor(client, headers, thesis_id, slot, professor):
    return client.put(
        f"/api/theses/{thesis_id}/tutors/{slot}",
        headers=headers,
        json={"professor_id": professor.professor_id},
    )


def test_only_admins_assign_tutors(client, world):
    headers = login(client, "pA")
    r = put_tutor(client, headers, world["t1"].thesis_id, "co-tutor", world["profs"]["pC"])
    assert r.status_code == 403


def test_assign_and_replace_tutors(client, admin, world):
    t1, profs = world["t1"].thesis_id, world["profs"]
    r = put_tutor(client, admin, t1, "co-tutor", profs["pC"])
    assert r.status_code == 200, r.text
    tutors = {t["role"]: t["professor"]["full_name"] for t in r.json()["tutors"]}
    assert tutors == {"Tutor": "pA Prof", "Co-Tutor": "pC Prof"}

    # Professor C now sees the thesis, as co-tutor.
    prof_c = login(client, "pC")
    listed = client.get("/api/theses", headers=prof_c).json()
    assert [(t["thesis_id"], t["my_roles"]) for t in listed] == [(t1, ["Co-Tutor"])]


def test_same_professor_cannot_be_tutor_and_cotutor(client, admin, world):
    r = put_tutor(client, admin, world["t1"].thesis_id, "co-tutor", world["profs"]["pA"])
    assert r.status_code == 409


def test_reviewer_cannot_be_tutor(client, admin, world):
    # pB is president of thesis 1.
    r = put_tutor(client, admin, world["t1"].thesis_id, "tutor", world["profs"]["pB"])
    assert r.status_code == 409
    assert "reviewer" in r.json()["detail"]


def test_cotutor_requires_main_tutor(client, admin, world, db):
    s3 = world["students"]["s3"].student_id
    created = client.post("/api/theses", headers=admin, json={**TOPIC, "student_id": s3}).json()
    r = put_tutor(client, admin, created["thesis_id"], "co-tutor", world["profs"]["pC"])
    assert r.status_code == 409


def test_remove_tutors(client, admin, world):
    t1, profs = world["t1"].thesis_id, world["profs"]
    put_tutor(client, admin, t1, "co-tutor", profs["pC"])
    assert client.delete(f"/api/theses/{t1}/tutors/tutor", headers=admin).status_code == 409
    assert client.delete(f"/api/theses/{t1}/tutors/co-tutor", headers=admin).status_code == 200
    r = client.delete(f"/api/theses/{t1}/tutors/tutor", headers=admin)
    assert r.status_code == 200
    assert r.json()["tutors"] == []
    assert client.delete(f"/api/theses/{t1}/tutors/tutor", headers=admin).status_code == 404


def test_closed_thesis_cannot_change_tutors(client, admin, world, db):
    world["t1"].status = ThesisStatus.DEFENDED
    db.commit()
    r = put_tutor(client, admin, world["t1"].thesis_id, "co-tutor", world["profs"]["pC"])
    assert r.status_code == 409
