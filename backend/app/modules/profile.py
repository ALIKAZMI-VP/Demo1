"""The salon's public profile: description, logo and gallery."""
import io
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Photo, Tenant, User
from app.modules.common import Input, Output, audit, get_owned, lock_tenant, optional_text
from app.modules.messages import salon_settings

router = APIRouter(tags=["profile"])
owner = require_permission("tenant.manage")
MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_GALLERY = 12
SIZES = {"logo": (400, 400), "gallery": (1600, 1600)}


class ProfileInput(Input):
    name: str = Field(min_length=2, max_length=200)
    about: optional_text(2000) = None
    website: optional_text(300) = None

    @field_validator("website")
    @classmethod
    def web_address(cls, value: str | None) -> str | None:
        if value and "://" not in value:
            value = f"https://{value}"
        if value:
            try:
                parts = urlsplit(value)
                good = parts.scheme in ("http", "https") and "." in (parts.hostname or "") and parts.port is not False
            except ValueError:  # for example a port that is not a number
                good = False
            if not good:
                raise ValueError("Enter a web address, for example https://example.com")
        return value


class PhotoOutput(Output):
    id: UUID
    kind: str


class ProfileOutput(Output):
    name: str
    about: str | None
    website: str | None
    photos: list[PhotoOutput]


def photos_of(db: Session, tenant_id: UUID) -> list[Photo]:
    return db.query(Photo).filter(Photo.tenant_id == tenant_id).order_by(Photo.kind.desc(), Photo.created_at).all()


def _output(db: Session, user: User) -> ProfileOutput:
    options = salon_settings(db, user.tenant_id)
    return ProfileOutput(name=db.get(Tenant, user.tenant_id).name, about=options.about, website=options.website,
                         photos=[PhotoOutput(id=p.id, kind=p.kind) for p in photos_of(db, user.tenant_id)])


@router.get("/profile", response_model=ProfileOutput)
def get_profile(db: Session = Depends(get_db), user: User = Depends(owner)):
    return _output(db, user)


@router.put("/profile", response_model=ProfileOutput)
def update_profile(payload: ProfileInput, request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    lock_tenant(db, user.tenant_id)
    tenant, options = db.get(Tenant, user.tenant_id), salon_settings(db, user.tenant_id)
    old = {"name": tenant.name, "about": options.about, "website": options.website}
    tenant.name, options.about, options.website = payload.name, payload.about, payload.website
    db.add(options)
    audit(db, request, user, "update", "profile", tenant.id, old=old, new=payload.model_dump())
    db.commit()
    return _output(db, user)


def clean_picture(data: bytes, size: tuple[int, int]) -> bytes:
    """Decode and write a new JPEG. This removes location data and anything hidden in the file."""
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                raise HTTPException(422, "This picture is too large. Use one below 50 megapixels.")
            picture = ImageOps.exif_transpose(picture).convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise HTTPException(422, "Choose a JPG, PNG or WebP picture") from error
    picture.thumbnail(size)
    page = Image.new("RGB", picture.size, "white")
    page.paste(picture, mask=picture)
    output = io.BytesIO()
    page.save(output, "JPEG", quality=85, optimize=True)
    return output.getvalue()


@router.post("/profile/photos", response_model=ProfileOutput, status_code=201)
def add_photo(request: Request, file: UploadFile, kind: Literal["logo", "gallery"] = Form(), db: Session = Depends(get_db),
              user: User = Depends(owner)):
    """A new logo replaces the old one."""
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The picture can be at most 8 MB")
    data = clean_picture(data, SIZES[kind])
    lock_tenant(db, user.tenant_id)
    existing = db.query(Photo).filter(Photo.tenant_id == user.tenant_id, Photo.kind == kind)
    if kind == "logo":
        existing.delete()
    elif existing.count() >= MAX_GALLERY:
        raise HTTPException(409, f"The gallery can hold {MAX_GALLERY} pictures. Remove one first.")
    photo = Photo(tenant_id=user.tenant_id, kind=kind, data=data)
    db.add(photo)
    db.flush()
    audit(db, request, user, "create", "photo", photo.id, new={"kind": kind})
    db.commit()
    return _output(db, user)


@router.delete("/profile/photos/{photo_id}", response_model=ProfileOutput)
def remove_photo(photo_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    photo = get_owned(db, Photo, photo_id, user.tenant_id, "Picture")
    audit(db, request, user, "delete", "photo", photo.id, old={"kind": photo.kind})
    db.delete(photo)
    db.commit()
    return _output(db, user)


@router.get("/public/photos/{photo_id}")
def picture(photo_id: UUID, db: Session = Depends(get_db)):
    photo = db.query(Photo).join(Tenant, Tenant.id == Photo.tenant_id).filter(
        Photo.id == photo_id, Tenant.status == "active").first()
    if not photo:
        raise HTTPException(404, "Picture not found")
    return Response(photo.data, media_type="image/jpeg", headers={
        "Cache-Control": "public, max-age=604800", "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "cross-origin"})
