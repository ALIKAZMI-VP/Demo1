"""Ratings: customers rate the branch in public; the salon rates customers in private."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, Customer, CustomerRating, Review, User
from app.modules.appointments import AppointmentOutput, appointment_output
from app.modules.branches import branch_zone
from app.modules.common import Input, Output, audit, get_owned, optional_text, to_local

router = APIRouter(tags=["reviews"])


class ReviewOutput(Output):
    id: UUID
    branch_name: str
    customer_name: str
    author: str
    rating: int
    comment: str | None
    reply: str | None
    day: str


class ReviewPage(Output):
    total: int
    average: float | None
    items: list[ReviewOutput]


class ReplyInput(Input):
    reply: optional_text(1000) = None


class CustomerRatingInput(Input):
    rating: int = Field(ge=1, le=5)
    note: optional_text(500) = None


def averages(db: Session, *filters) -> dict[UUID, tuple[float, int]]:
    """Average stars and number of reviews for each branch."""
    rows = db.query(Review.branch_id, func.avg(Review.rating), func.count(Review.id)).filter(*filters).group_by(Review.branch_id)
    return {branch_id: (round(float(average), 1), count) for branch_id, average, count in rows}


def overall(ratings: list[tuple[float, int]]) -> tuple[float | None, int]:
    count = sum(number for _, number in ratings)
    return (round(sum(stars * number for stars, number in ratings) / count, 1) if count else None), count


@router.get("/reviews", response_model=ReviewPage)
def list_reviews(limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
                 db: Session = Depends(get_db), user: User = Depends(require_permission("customers.manage"))):
    query = db.query(Review, Branch, Customer).join(Branch, Branch.id == Review.branch_id).join(
        Appointment, Appointment.id == Review.appointment_id).join(Customer, Customer.id == Appointment.customer_id).filter(
        Review.tenant_id == user.tenant_id)
    average = db.query(func.avg(Review.rating)).filter(Review.tenant_id == user.tenant_id).scalar()
    rows = query.order_by(Review.created_at.desc()).offset(offset).limit(limit)
    return {"total": query.count(), "average": round(float(average), 1) if average is not None else None, "items": [
        ReviewOutput(id=r.id, branch_name=b.name, customer_name=c.full_name, author=r.author, rating=r.rating,
                     comment=r.comment, reply=r.reply, day=to_local(r.created_at, branch_zone(b))[:10]) for r, b, c in rows]}


@router.put("/reviews/{review_id}/reply", status_code=204)
def reply(review_id: UUID, payload: ReplyInput, request: Request, db: Session = Depends(get_db),
          user: User = Depends(require_permission("catalog.manage"))):
    """The salon can answer in public, but cannot change or remove a review."""
    row = get_owned(db, Review, review_id, user.tenant_id, "Review")
    audit(db, request, user, "reply", "review", row.id, old={"reply": row.reply}, new={"reply": payload.reply})
    row.reply = payload.reply
    db.commit()


@router.put("/appointments/{appointment_id}/customer-rating", response_model=AppointmentOutput)
def rate_customer(appointment_id: UUID, payload: CustomerRatingInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("customers.manage"))):
    row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment", lock=True)
    if row.status not in ("completed", "no_show"):
        raise HTTPException(409, "Rate the customer after the visit or a no-show")
    saved = db.query(CustomerRating).filter(CustomerRating.appointment_id == row.id).first()
    if not saved:
        saved = CustomerRating(tenant_id=user.tenant_id, appointment_id=row.id, customer_id=row.customer_id)
        db.add(saved)
    saved.rating, saved.note, saved.created_by = payload.rating, payload.note, user.id
    audit(db, request, user, "rate", "customer", row.customer_id, new={"rating": payload.rating})
    db.commit()
    db.expire_all()
    return appointment_output(db.query(Appointment).populate_existing().filter(Appointment.id == row.id).one())
