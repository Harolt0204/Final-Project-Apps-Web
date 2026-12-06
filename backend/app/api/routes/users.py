"""User account administration (administrators only).

General coordination manages every account and is the only one that creates
administrators, including school administrators (DEC-42). A school administrator
manages the accounts of their school's students and professors."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.security import hash_password, now_local
from app.db import get_db
from app.models import Professor, School, Student, User, UserRole
from app.schemas.users import UserCreate, UserOut, UserUpdate
from app.services.access import account_in_scope, in_scope

router = APIRouter(prefix="/api/users", tags=["Users"])
admin = Depends(require_roles(UserRole.ADMIN))


@router.get("", response_model=list[UserOut])
def list_users(current: User = admin, db: Session = Depends(get_db)) -> list[User]:
    users = db.scalars(select(User).order_by(User.role, User.username))
    return [u for u in users if account_in_scope(current, u)]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, current: User = admin, db: Session = Depends(get_db)) -> User:
    if data.role == UserRole.ADMIN and current.school_id is not None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only general coordination can create administrators"
        )
    if data.school_id is not None and db.get(School, data.school_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "School not found")
    # A school administrator only opens accounts for people of their school.
    if data.student_id is not None and not in_scope(current, db.get(Student, data.student_id)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Student not found")
    if data.professor_id is not None and not in_scope(
        current, db.get(Professor, data.professor_id)
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Professor not found")

    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        role=data.role,
        student_id=data.student_id,
        professor_id=data.professor_id,
        school_id=data.school_id,
    )
    db.add(user)
    db.commit()  # duplicates raise IntegrityError -> 409 (see app.main)
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    data: UserUpdate,
    db: Session = Depends(get_db),
    current: User = admin,
) -> User:
    user = db.get(User, user_id)
    if user is None or not account_in_scope(current, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if data.is_active is False and user.user_id == current.user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot deactivate your own account")

    if data.is_active is not None:
        user.is_active = data.is_active
    if data.password is not None:
        # An admin reset also closes the user's open sessions.
        user.password_hash = hash_password(data.password)
        user.password_changed_at = now_local()
    db.commit()
    db.refresh(user)
    return user
