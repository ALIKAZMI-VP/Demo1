"""Public booking pages. Nothing here needs a login, so every reply is limited to what a customer may see."""
from datetime import date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Appointment, Branch, Currency, Customer, CustomerAccount, Review, Service, Staff, Tenant, TenantSettings, utc_now,
)
from app.modules import booking, messages, whatsapp_messages
from app.modules.appointments import AppointmentInput, RescheduleInput, local_minute, create, length, move, set_status
from app.modules.branches import branch_zone
from app.modules.common import (
    DayHours, Input, Money, Output, Visitor, as_utc, get_owned, lock_tenant, normalize_phone, optional_text, to_local,
)
from app.modules.accounts import current_account, optional_account, own_appointments
from app.modules.limits import Limit
from app.modules.services import offered_at, price_at

router = APIRouter(prefix="/public", tags=["online booking"])
MAX_OPEN_BOOKINGS = 3  # per phone number, made online


looking = Limit(240, 60)
booking_limit = Limit(10, 3600)


class PublicBranch(Output):
    id: UUID
    name: str
    phone: str | None
    whatsapp: str | None
    address: str | None
    city: str | None
    timezone_id: str
    hours: list[DayHours]


class PublicService(Output):
    id: UUID
    name: str
    category: str | None
    description: str | None
    duration_minutes: int
    prices: dict[UUID, Money] = Field(description="Price at each branch that offers it")


class PublicStaff(Output):
    id: UUID
    full_name: str
    branch_id: UUID
    service_ids: list[UUID]


class PublicSalon(Output):
    name: str
    currency_code: str
    window_days: int
    change_notice_hours: int
    guest_booking: bool
    whatsapp_messages: bool  # can customers ask for messages on WhatsApp?
    branches: list[PublicBranch]
    services: list[PublicService]
    staff: list[PublicStaff]


class OnlineBooking(Input):
    branch_id: UUID
    staff_id: UUID | None = Field(default=None, description="Empty means anyone who is free")
    service_ids: list[UUID] = Field(min_length=1, max_length=10)
    local_start: datetime
    # Needed only when booking without an account.
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, min_length=5, max_length=40)
    email: EmailStr | None = None
    notes: optional_text(500) = None
    whatsapp_updates: bool = False  # the customer asked for messages about this appointment
    _minute = field_validator("local_start")(local_minute)


class MoveInput(Input):
    local_start: datetime
    _minute = field_validator("local_start")(local_minute)


class PublicAppointment(Output):
    salon_name: str
    salon_slug: str
    branch_name: str
    branch_address: str | None
    branch_phone: str | None
    branch_whatsapp: str | None
    timezone_id: str
    local_start: str
    local_end: str
    staff_id: UUID
    staff_name: str
    services: list[str]
    total_price: Money
    currency_code: str
    status: str
    can_change: bool
    window_days: int
    manage_token: str
    can_review: bool
    review_rating: int | None
    review_comment: str | None
    review_reply: str | None


def _salon(db: Session, slug: str) -> tuple[Tenant, TenantSettings]:
    tenant = db.query(Tenant).filter(Tenant.slug == slug, Tenant.status == "active").first()
    options = messages.salon_settings(db, tenant.id) if tenant else None
    if not options or not options.online_booking:
        raise HTTPException(404, "Online booking is not available for this salon")
    return tenant, options


def _open_branch(db: Session, tenant_id: UUID, branch_id: UUID) -> Branch:
    branch = get_owned(db, Branch, branch_id, tenant_id, "Branch")
    if not branch.active:
        raise HTTPException(404, "Branch not found")
    return branch


def _able_staff(db: Session, branch: Branch, service_ids: list[UUID], staff_id: UUID | None) -> list[Staff]:
    people = db.query(Staff).filter(Staff.tenant_id == branch.tenant_id, Staff.branch_id == branch.id,
                                    Staff.active.is_(True)).order_by(Staff.full_name)
    return [p for p in people if (not staff_id or p.id == staff_id)
            and set(service_ids) <= {link.service_id for link in p.service_links}]


def _in_window(options: TenantSettings, branch: Branch, local: datetime) -> bool:
    now = utc_now()
    try:
        start = booking.local_to_utc(local, branch_zone(branch))
    except ValueError:
        return False
    last_day = now.astimezone(branch_zone(branch)).date() + timedelta(days=options.booking_window_days)
    return start >= now + timedelta(hours=options.booking_notice_hours) and local.date() <= last_day


def _free(db: Session, options: TenantSettings, branch: Branch, person: Staff, day: date, minutes: int, buffer: int,
          ignore: UUID | None = None) -> list[str]:
    return [slot for slot in booking.free_slots(db, branch, person, day, minutes, buffer, ignore)
            if _in_window(options, branch, datetime.fromisoformat(f"{day}T{slot}"))]


def _load_services(db: Session, branch: Branch, service_ids: list[UUID]) -> tuple[list[Service], int, int]:
    services = booking.load_services(db, Visitor(branch.tenant_id), service_ids)
    if not services or not all(offered_at(s, branch.id) for s in services):
        raise HTTPException(422, "Choose at least one service we offer")
    return services, sum(s.duration_minutes for s in services), max(s.buffer_minutes for s in services)


def _public(db: Session, appointment_id: UUID) -> PublicAppointment:
    row = db.query(Appointment).populate_existing().filter(Appointment.id == appointment_id).one()
    tenant, options = db.get(Tenant, row.tenant_id), messages.salon_settings(db, row.tenant_id)
    zone = branch_zone(row.branch)
    return PublicAppointment(
        salon_name=tenant.name, salon_slug=tenant.slug, branch_name=row.branch.name,
        branch_address=", ".join(filter(None, (row.branch.address, row.branch.city))) or None,
        branch_phone=row.branch.phone, branch_whatsapp=row.branch.whatsapp, timezone_id=row.branch.timezone_id, local_start=to_local(row.starts_at, zone),
        local_end=to_local(row.ends_at, zone), staff_id=row.staff_id, staff_name=row.staff.full_name,
        services=[line.name for line in row.lines], total_price=row.total_price, currency_code=row.currency_code,
        status=row.status, can_change=_can_change(options, row), window_days=options.booking_window_days,
        manage_token=messages.manage_token(row.id), can_review=row.status == "completed",
        review_rating=row.review.rating if row.review else None,
        review_comment=row.review.comment if row.review else None, review_reply=row.review.reply if row.review else None,
    )


def _can_change(options: TenantSettings, row: Appointment) -> bool:
    latest = as_utc(row.starts_at) - timedelta(hours=options.change_notice_hours)
    return row.status in ("booked", "confirmed") and utc_now() < latest


@router.get("/salons/{slug}", response_model=PublicSalon, dependencies=[Depends(looking)])
def salon(slug: str, db: Session = Depends(get_db)):
    tenant, options = _salon(db, slug)
    currency = db.query(Currency).filter(Currency.code == tenant.currency_code).one()
    services = db.query(Service).filter(Service.tenant_id == tenant.id, Service.active.is_(True)).order_by(
        Service.category, Service.name).all()
    offered = {s.id for s in services}
    branches = db.query(Branch).filter(Branch.tenant_id == tenant.id, Branch.active.is_(True)).order_by(
        Branch.created_at).all()
    staff = [person for branch in branches for person in _able_staff(db, branch, [], None)]
    link = whatsapp_messages.account(db, tenant.id)
    return PublicSalon(
        name=tenant.name, currency_code=currency.code, window_days=options.booking_window_days,
        change_notice_hours=options.change_notice_hours, guest_booking=options.guest_booking, branches=branches,
        whatsapp_messages=bool(link and link.customer_messages),
        services=[PublicService(
            id=s.id, name=s.name, category=s.category, description=s.description, duration_minutes=s.duration_minutes,
            prices={b.id: price_at(s, b.id) for b in branches if offered_at(s, b.id)}) for s in services],
        staff=[PublicStaff(id=p.id, full_name=p.full_name, branch_id=p.branch_id,
                           service_ids=[link.service_id for link in p.service_links if link.service_id in offered])
               for p in staff],
    )


@router.get("/salons/{slug}/slots", response_model=list[str], dependencies=[Depends(looking)])
def slots(slug: str, branch_id: UUID, day: date, service_ids: list[UUID] = Query(max_length=10),
          staff_id: UUID | None = None, db: Session = Depends(get_db)):
    """Free start times with one person, or with anyone when staff_id is empty."""
    tenant, options = _salon(db, slug)
    branch = _open_branch(db, tenant.id, branch_id)
    _, minutes, buffer = _load_services(db, branch, service_ids)
    return sorted({slot for person in _able_staff(db, branch, service_ids, staff_id)
                   for slot in _free(db, options, branch, person, day, minutes, buffer)})


@router.post("/salons/{slug}/bookings", response_model=PublicAppointment, status_code=201,
             dependencies=[Depends(booking_limit)])
def book(slug: str, payload: OnlineBooking, request: Request, db: Session = Depends(get_db),
         account: CustomerAccount | None = Depends(optional_account)):
    tenant, options = _salon(db, slug)
    if not account:
        if not options.guest_booking:
            raise HTTPException(401, "Please sign in to book")
        if not (payload.full_name and payload.phone and payload.email):
            raise HTTPException(422, "Enter your name, phone and email")
    name = account.full_name if account else payload.full_name
    email = account.email if account else str(payload.email).lower()
    visitor = Visitor(tenant.id)
    branch = _open_branch(db, tenant.id, payload.branch_id)
    _, minutes, buffer = _load_services(db, branch, payload.service_ids)
    day, clock = payload.local_start.date(), payload.local_start.strftime("%H:%M")
    free = [person for person in _able_staff(db, branch, payload.service_ids, payload.staff_id)
            if clock in _free(db, options, branch, person, day, minutes, buffer)]
    if not free:
        raise HTTPException(409, booking.TAKEN)
    start, end = booking.day_bounds(day, branch_zone(branch))
    person = min(free, key=lambda p: booking.busy_query(db, p, start, end, None).count())  # share the work out
    phone = account.phone if account else normalize_phone(db, visitor, payload.phone)
    lock_tenant(db, tenant.id)
    here = db.query(Customer).filter(Customer.tenant_id == tenant.id)
    customer = here.filter(Customer.account_id == account.id).first() if account else None
    if account and not customer and account.email_verified_at:
        # The address was confirmed, so this is the same person the salon already knows.
        customer = here.filter(Customer.email == email, Customer.account_id.is_(None)).first()
        if customer:
            customer.account_id = account.id
    customer = customer or here.filter(Customer.phone == phone).first()
    if customer and not customer.active:
        raise HTTPException(409, "Please call the salon to make this booking")
    note = payload.notes
    if customer:
        upcoming = db.query(Appointment.id).filter(
            Appointment.customer_id == customer.id, Appointment.source == "online", Appointment.starts_at > utc_now(),
            Appointment.status.in_(("booked", "confirmed"))).count()
        if upcoming >= MAX_OPEN_BOOKINGS:
            raise HTTPException(409, "This phone number already has several bookings. Please call the salon.")
        # Unless the record is linked to this account, nothing proves it is the same person. Leave it as it is.
        if customer.full_name.casefold() != name.casefold():
            note = "\n".join(filter(None, (f"Name given online: {name}", note)))
    else:
        customer = Customer(tenant_id=tenant.id, full_name=name, phone=phone, email=email,
                            account_id=account.id if account else None)
        db.add(customer)
        db.flush()
    row = create(db, request, visitor, AppointmentInput(
        branch_id=branch.id, staff_id=person.id, customer_id=customer.id, service_ids=payload.service_ids,
        local_start=payload.local_start, notes=note,
    ), source="online", contact_email=email, account_id=account.id if account else None,
        contact_whatsapp=phone if payload.whatsapp_updates else None)
    messages.queue(db, row, "booked", by_customer=True)
    db.commit()
    return _public(db, row.id)


def _managed(token: str, db: Session, lock: bool = False) -> Appointment:
    appointment_id = messages.read_manage_token(token)
    query = db.query(Appointment).filter(Appointment.id == appointment_id)
    row = (query.with_for_update(of=Appointment) if lock else query).first() if appointment_id else None
    if not row or db.get(Tenant, row.tenant_id).status != "active":
        raise HTTPException(404, "This link is not valid")
    return row


def _changeable(token: str, db: Session) -> tuple[Appointment, TenantSettings]:
    row = _managed(token, db, lock=True)
    options = messages.salon_settings(db, row.tenant_id)
    if not _can_change(options, row):
        raise HTTPException(409, "This appointment can no longer be changed online. Please call the salon.")
    return row, options


@router.get("/manage/{token}", response_model=PublicAppointment, dependencies=[Depends(looking)])
def view(token: str, db: Session = Depends(get_db)):
    return _public(db, _managed(token, db).id)


@router.get("/manage/{token}/slots", response_model=list[str], dependencies=[Depends(looking)])
def move_slots(token: str, day: date, db: Session = Depends(get_db)):
    """Other free times with the same person."""
    row = _managed(token, db)
    return _free(db, messages.salon_settings(db, row.tenant_id), row.branch, row.staff, day, *length(row), row.id)


@router.post("/manage/{token}/move", response_model=PublicAppointment, dependencies=[Depends(looking)])
def move_booking(token: str, payload: MoveInput, request: Request, db: Session = Depends(get_db)):
    row, options = _changeable(token, db)
    if not _in_window(options, row.branch, payload.local_start):
        raise HTTPException(422, "Choose one of the times shown")
    move(db, request, Visitor(row.tenant_id), row,
         RescheduleInput(staff_id=row.staff_id, local_start=payload.local_start))
    messages.queue(db, row, "moved", by_customer=True)
    db.commit()
    return _public(db, row.id)


@router.post("/manage/{token}/cancel", response_model=PublicAppointment, dependencies=[Depends(looking)])
def cancel_booking(token: str, request: Request, db: Session = Depends(get_db)):
    row, _ = _changeable(token, db)
    set_status(db, request, Visitor(row.tenant_id), row, "cancelled")
    messages.queue(db, row, "cancelled", by_customer=True)
    db.commit()
    return _public(db, row.id)


class ReviewInput(Input):
    rating: int = Field(ge=1, le=5)
    comment: optional_text(1000) = None


def _public_name(row: Appointment, db: Session) -> str:
    """"Ayesha N." for signed-in customers. Someone without an account stays unnamed."""
    account = db.get(CustomerAccount, row.account_id) if row.account_id else None
    if not account:
        return "Customer"
    first, *rest = account.full_name.split()
    return f"{first} {rest[-1][0].upper()}." if rest else first


@router.post("/manage/{token}/review", response_model=PublicAppointment, dependencies=[Depends(looking)])
def review(token: str, payload: ReviewInput, db: Session = Depends(get_db)):
    """Rate a completed visit. Sending again changes the rating."""
    row = _managed(token, db, lock=True)
    if row.status != "completed":
        raise HTTPException(409, "You can rate the salon after your visit")
    saved = db.query(Review).filter(Review.appointment_id == row.id).first()
    if not saved:
        saved = Review(tenant_id=row.tenant_id, appointment_id=row.id, branch_id=row.branch_id)
        db.add(saved)
    saved.rating, saved.comment, saved.author = payload.rating, payload.comment, _public_name(row, db)
    db.commit()
    return _public(db, row.id)


@router.get("/my-appointments", response_model=list[PublicAppointment])
def my_appointments(account: CustomerAccount = Depends(current_account), db: Session = Depends(get_db)):
    rows = own_appointments(db, account).order_by(Appointment.starts_at.desc()).limit(100)
    return [_public(db, row.id) for row in rows.all()]
