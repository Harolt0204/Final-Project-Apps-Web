"""Private, immutable PDF versions for approved theses."""

import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.engine import ScalarResult
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.models import ManuscriptVersion, Thesis, ThesisStatus, User, UserRole
from app.services.access import get_visible_thesis

MAX_PDF_BYTES = 10 * 1024 * 1024
UPLOAD_STATES = {ThesisStatus.TOPIC_APPROVED, ThesisStatus.THESIS_I, ThesisStatus.THESIS_II}


def latest_version(db: Session, thesis_id: int, *, lock: bool = False) -> ManuscriptVersion | None:
    query = (
        select(ManuscriptVersion)
        .where(ManuscriptVersion.thesis_id == thesis_id)
        .order_by(ManuscriptVersion.version_number.desc())
        .limit(1)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def visible_versions(
    db: Session, user: User, thesis: Thesis, version_id: int | None = None
) -> ScalarResult[ManuscriptVersion]:
    query = select(ManuscriptVersion).where(ManuscriptVersion.thesis_id == thesis.thesis_id)
    if user.role == UserRole.PROFESSOR and not any(
        tutor.professor_id == user.professor_id for tutor in thesis.tutors
    ):
        query = query.where(ManuscriptVersion.submitted_at.is_not(None))
    if version_id is not None:
        query = query.where(ManuscriptVersion.version_id == version_id)
    return db.scalars(query.order_by(ManuscriptVersion.version_number.desc()))


def storage_path(version: ManuscriptVersion) -> Path:
    return get_settings().manuscript_storage_dir / f"{version.storage_key}.pdf"


def upload(db: Session, user: User, thesis_id: int, file: UploadFile) -> ManuscriptVersion:
    get_visible_thesis(db, user, thesis_id)
    thesis = db.scalar(
        select(Thesis)
        .where(Thesis.thesis_id == thesis_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if thesis is None or thesis.student_id != user.student_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Thesis not found")
    if thesis.status not in UPLOAD_STATES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Manuscript uploads are closed at this stage")

    filename = re.sub(
        r"[\x00-\x1f\x7f]", "", (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    )
    if not filename.lower().endswith(".pdf") or file.file.read(5) != b"%PDF-":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a PDF manuscript")
    if file.size is None or file.size > MAX_PDF_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The PDF must be 10 MB or smaller")
    file.file.seek(0)

    previous = latest_version(db, thesis_id, lock=True)
    version = ManuscriptVersion(
        thesis_id=thesis_id,
        version_number=previous.version_number + 1 if previous else 1,
        storage_key=uuid4().hex,
        filename=filename[:251] + filename[-4:] if len(filename) > 255 else filename,
        size_bytes=file.size,
    )
    path = storage_path(version)
    path.parent.mkdir(parents=True, exist_ok=True)
    output = path.open("xb")
    try:
        with output:
            while chunk := file.file.read(64 * 1024):
                output.write(chunk)
        db.add(version)
        db.flush()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    # An interrupted commit can have succeeded in MySQL. Keep the PDF in that case.
    db.commit()
    return version
