"""The contact form on the front page."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Enquiry, Notification, utc_now
from app.modules import messages
from app.modules.common import Input, OptionalEmail, Output, optional_text
from app.modules.limits import Limit

router = APIRouter(prefix="/public", tags=["contact"])
contact_limit = Limit(5, 3600)
MAX_EMAILS_A_DAY = 100  # everything is still saved


class ContactInput(Input):
    name: str = Field(min_length=2, max_length=200)
    phone: optional_text(40) = Field(default=None)
    email: OptionalEmail = None
    salon: optional_text(200) = None
    message: str = Field(min_length=5, max_length=3000)
    website: str = Field(default="", max_length=300, description="Hidden on the page. Only robots fill it in")

    @model_validator(mode="after")
    def reachable(self):
        if not (self.phone or self.email):
            raise ValueError("Give a phone number or an email address, so we can answer")
        if self.phone and not 7 <= sum(c.isdigit() for c in self.phone) <= 15:
            raise ValueError("Enter a valid phone number")
        return self


class ContactOutput(Output):
    whatsapp: str | None


@router.get("/contact", response_model=ContactOutput)
def contact_details():
    return ContactOutput(whatsapp=settings.contact_whatsapp or None)


@router.post("/contact", status_code=204, dependencies=[Depends(contact_limit)])
def write_to_us(payload: ContactInput, db: Session = Depends(get_db)):
    """Save the message, then email it in the background."""
    if payload.website:
        return
    row = Enquiry(**payload.model_dump(exclude={"website"}))
    db.add(row)
    today = db.query(Notification.id).filter(Notification.kind == "contact",
                                             Notification.created_at > utc_now() - timedelta(days=1)).count()
    if settings.contact_email and today < MAX_EMAILS_A_DAY:
        name = " ".join(row.name.split())
        db.add(Notification(
            kind="contact", recipient=settings.contact_email, sender_name=settings.app_name,
            subject=f"New enquiry from {name}",
            body="\n".join([f"Name: {name}", f"Salon: {row.salon or '-'}", f"Phone: {row.phone or '-'}",
                            f"Email: {row.email or '-'}", "", row.message, "", f"Sent from the {settings.app_name} front page."])))
    db.commit()
    messages.wake()
