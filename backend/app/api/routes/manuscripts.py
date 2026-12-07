"""Authenticated manuscript upload, listing and download."""

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.api.deps import get_current_user, require_roles
from app.db import get_db
from app.models import User, UserRole
from app.services import manuscripts
from app.services.access import get_visible_thesis

router = APIRouter(prefix="/api/theses/{thesis_id}/manuscripts", tags=["Manuscripts"])


class ManuscriptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_id: int
    version_number: int
    filename: str
    size_bytes: int
    created_at: dt.datetime
    submitted_at: dt.datetime | None


@router.get("", response_model=list[ManuscriptOut])
def list_versions(
    thesis_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    thesis = get_visible_thesis(db, user, thesis_id)
    return manuscripts.visible_versions(db, user, thesis).all()


@router.post(
    "",
    response_model=ManuscriptOut,
    status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def upload_version(
    thesis_id: int,
    request: Request,
    user: User = Depends(require_roles(UserRole.STUDENT)),
    db: Session = Depends(get_db),
) -> ManuscriptOut:
    # Bound multipart overhead as well as the file before Starlette spools the request.
    content_length = request.headers.get("content-length", "")
    if not content_length.isdecimal():
        raise HTTPException(status.HTTP_411_LENGTH_REQUIRED, "Upload a PDF file with a known size")
    if len(content_length) > 10 or int(content_length) > manuscripts.MAX_PDF_BYTES + 64 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The PDF must be 10 MB or smaller")
    async with request.form(max_files=1, max_fields=0) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a PDF manuscript")

        def save() -> ManuscriptOut:
            return ManuscriptOut.model_validate(manuscripts.upload(db, user, thesis_id, file))

        return await run_in_threadpool(save)


@router.get("/{version_id}/download", response_class=FileResponse, response_model=None)
def download_version(
    thesis_id: int,
    version_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thesis = get_visible_thesis(db, user, thesis_id)
    version = manuscripts.visible_versions(db, user, thesis, version_id).first()
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manuscript not found")
    path = manuscripts.storage_path(version)
    if not path.is_file():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The manuscript file is unavailable"
        )
    return FileResponse(path, media_type="application/pdf", filename=version.filename)
