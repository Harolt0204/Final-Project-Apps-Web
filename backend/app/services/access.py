"""Per-thesis authorization (DEC-07).

Global roles say what kind of user someone is. What a professor may do on a given
thesis comes from the assignment tables: the same professor can be the tutor of one
thesis and a reviewer of another. A user who takes no part in a thesis cannot see it:
the API answers 404, so it does not even reveal that the thesis exists
(OWASP API1:2023, Broken Object Level Authorization).

School administrators (DEC-42) follow the same rule one level up: they see the theses
of their school's students, and only the students, professors and accounts of their
school. General coordination (an administrator without a school) sees everything.
"""

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Professor,
    ReviewerAssignment,
    Student,
    Thesis,
    TutorAssignment,
    User,
    UserRole,
)

THESIS_LOAD_OPTIONS = (
    selectinload(Thesis.student),
    selectinload(Thesis.tutors).selectinload(TutorAssignment.professor),
    selectinload(Thesis.reviewers).selectinload(ReviewerAssignment.professor),
)


def visibility_clause(user: User) -> ColumnElement[bool] | None:
    """Condition on Thesis.thesis_id / Thesis.student_id for what the user may see;
    None means everything (general coordination)."""
    if user.role == UserRole.ADMIN:
        if user.school_id is None:
            return None
        # School administrator: theses whose student belongs to their school.
        of_school = select(Student.student_id).where(Student.school_id == user.school_id)
        return Thesis.student_id.in_(of_school)
    if user.role == UserRole.STUDENT:
        return Thesis.student_id == user.student_id

    # Professor: only theses where they hold a tutor or reviewer assignment.
    as_tutor = select(TutorAssignment.thesis_id).where(
        TutorAssignment.professor_id == user.professor_id
    )
    as_reviewer = select(ReviewerAssignment.thesis_id).where(
        ReviewerAssignment.professor_id == user.professor_id
    )
    return or_(Thesis.thesis_id.in_(as_tutor), Thesis.thesis_id.in_(as_reviewer))


def visible_theses_query(user: User) -> Select[tuple[Thesis]]:
    query = select(Thesis).options(*THESIS_LOAD_OPTIONS).order_by(Thesis.thesis_id)
    clause = visibility_clause(user)
    return query if clause is None else query.where(clause)


def get_visible_thesis(db: Session, user: User, thesis_id: int) -> Thesis:
    thesis = db.scalars(visible_theses_query(user).where(Thesis.thesis_id == thesis_id)).first()
    if thesis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Thesis not found")
    return thesis


def roles_on_thesis(user: User, thesis: Thesis) -> list[str]:
    """The user's roles on this specific thesis, e.g. ['Tutor'] or ['President']."""
    if user.role == UserRole.ADMIN:
        return ["Administrator"]  # only reached for theses the administrator may see
    if user.role == UserRole.STUDENT:
        return ["Student"] if thesis.student_id == user.student_id else []

    roles = [t.role.value for t in thesis.tutors if t.professor_id == user.professor_id]
    roles += [r.role.value for r in thesis.reviewers if r.professor_id == user.professor_id]
    return roles


# ------------------------------------------------------------ school administrators


def in_scope(user: User, person: Student | Professor | None) -> bool:
    """Whether an administrator manages this student or professor."""
    if person is None:
        return False
    return user.school_id is None or person.school_id == user.school_id


def require_in_scope(user: User, person: Student | Professor | None, label: str):
    """404 for people outside a school administrator's school, as for theses."""
    if not in_scope(user, person):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return person


def check_school_choice(user: User, school_id: int | None) -> int | None:
    """School administrators create and move people only within their own school.
    Returns the school to store (their own when none was given)."""
    if user.school_id is None:
        return school_id
    if school_id not in (None, user.school_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You can only manage people of your own school"
        )
    return user.school_id


def account_in_scope(user: User, account: User) -> bool:
    """General coordination manages every account; a school administrator, only the
    accounts of their school's students and professors."""
    if user.school_id is None:
        return True
    if account.role == UserRole.ADMIN:
        return account.user_id == user.user_id
    return in_scope(user, account.student or account.professor)
