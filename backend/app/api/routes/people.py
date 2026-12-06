"""Students and professors (administrators only).

A school administrator (DEC-42) manages the students and professors of their school.
They can still read the list of every professor, because thesis committees may include
professors of other schools; they cannot change those professors."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_roles
from app.db import get_db
from app.models import Professor, Student, User, UserRole
from app.schemas.people import (
    PersonCreate,
    PersonUpdate,
    ProfessorOut,
    StudentCreate,
    StudentOut,
    StudentUpdate,
)
from app.services.access import check_school_choice, require_in_scope
from app.services.people import create_person, delete_person, update_person

students = APIRouter(prefix="/api/students", tags=["Students"])
professors = APIRouter(prefix="/api/professors", tags=["Professors"])
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]

Search = Annotated[str | None, Query(max_length=100, description="Name, e-mail or national id")]


def _search(model, q: str | None):
    query = select(model).order_by(model.last_name, model.first_name)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.where(
            or_(
                func.lower(model.first_name + " " + model.last_name).like(like),
                func.lower(model.email).like(like),
                model.national_id.like(like),
            )
        )
    return query


def _get_or_404(db: Session, model, pk: int, user: User | None = None):
    """The person, or 404 if it does not exist or (when `user` is given) is outside a
    school administrator's school."""
    person = db.get(model, pk)
    if person is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found")
    if user is not None:
        require_in_scope(user, person, model.__name__)
    return person


def _with_school(user: User, data):
    """New people of a school administrator always belong to their school."""
    data.school_id = check_school_choice(user, data.school_id)
    return data


def _check_move(user: User, data) -> None:
    if "school_id" in data.model_fields_set:
        check_school_choice(user, data.school_id)


# ---------------------------------------------------------------------------- students


@students.get("", response_model=list[StudentOut])
def list_students(user: Admin, q: Search = None, db: Session = Depends(get_db)) -> list[Student]:
    query = _search(Student, q).options(
        selectinload(Student.school), selectinload(Student.account), selectinload(Student.thesis)
    )
    if user.school_id is not None:
        query = query.where(Student.school_id == user.school_id)
    return list(db.scalars(query))


@students.post("", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(user: Admin, data: StudentCreate, db: Session = Depends(get_db)) -> Student:
    return create_person(db, Student, _with_school(user, data))


@students.get("/{student_id}", response_model=StudentOut)
def get_student(user: Admin, student_id: int, db: Session = Depends(get_db)) -> Student:
    return _get_or_404(db, Student, student_id, user)


@students.patch("/{student_id}", response_model=StudentOut)
def update_student(
    user: Admin, student_id: int, data: StudentUpdate, db: Session = Depends(get_db)
) -> Student:
    student = _get_or_404(db, Student, student_id, user)
    _check_move(user, data)
    return update_person(db, student, data)


@students.delete("/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_student(user: Admin, student_id: int, db: Session = Depends(get_db)) -> Response:
    delete_person(db, _get_or_404(db, Student, student_id, user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -------------------------------------------------------------------------- professors


@professors.get("", response_model=list[ProfessorOut])
def list_professors(
    _user: Admin,
    q: Search = None,
    school_id: Annotated[int | None, Query(description="Only professors of this school")] = None,
    db: Session = Depends(get_db),
) -> list[Professor]:
    """Every professor (committees may mix schools); `school_id` narrows the list."""
    query = _search(Professor, q).options(
        selectinload(Professor.school), selectinload(Professor.account)
    )
    if school_id is not None:
        query = query.where(Professor.school_id == school_id)
    return list(db.scalars(query))


@professors.post("", response_model=ProfessorOut, status_code=status.HTTP_201_CREATED)
def create_professor(user: Admin, data: PersonCreate, db: Session = Depends(get_db)) -> Professor:
    return create_person(db, Professor, _with_school(user, data))


@professors.get("/{professor_id}", response_model=ProfessorOut)
def get_professor(_user: Admin, professor_id: int, db: Session = Depends(get_db)) -> Professor:
    return _get_or_404(db, Professor, professor_id)


@professors.patch("/{professor_id}", response_model=ProfessorOut)
def update_professor(
    user: Admin, professor_id: int, data: PersonUpdate, db: Session = Depends(get_db)
) -> Professor:
    professor = _get_or_404(db, Professor, professor_id, user)
    _check_move(user, data)
    return update_person(db, professor, data)


@professors.delete("/{professor_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_professor(user: Admin, professor_id: int, db: Session = Depends(get_db)) -> Response:
    delete_person(db, _get_or_404(db, Professor, professor_id, user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
