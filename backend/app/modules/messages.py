"""Appointment messages: written in the same transaction as the booking, sent by a background worker."""
import base64
import hashlib
import hmac
import logging
import smtplib
import ssl
import threading
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import (
    Appointment, Branch, Customer, EmailToken, Notification, RefreshToken, Staff, Tenant, TenantSettings, WhatsAppMessage,
    utc_now,
)
from app.modules import whatsapp_messages
from app.modules.branches import branch_zone
from app.modules.common import as_utc

log = logging.getLogger("uvicorn.error")
POLL_SECONDS = 5
REMINDER_EVERY = 12  # polls
CLEAN_EVERY = 12 * 60 * 6  # polls, about every 6 hours
RETRY_AFTER = [timedelta(minutes=m) for m in (1, 5, 30, 120)]  # then give up
CLAIM = timedelta(minutes=5)  # another worker may retry if this one stops while sending
Sender = Callable[[str, str, str, str], None]  # sender name, recipient, subject, body

SUBJECTS = {
    "booked": "Your appointment at {salon} on {day}",
    "moved": "Your appointment at {salon} has moved to {day}",
    "cancelled": "Your appointment at {salon} on {day} is cancelled",
    "reminder": "Reminder: your appointment at {salon} on {day}",
    "review": "How was your visit to {salon}?",
}
OPENINGS = {
    "booked": "Your appointment is booked.",
    "moved": "Your appointment has a new time.",
    "cancelled": "Your appointment is cancelled.",
    "reminder": "This is a reminder of your appointment.",
    "review": "Thank you for your visit. We would love to know how it went.",
}
ALERTS = {"booked": "New online booking", "moved": "Moved by the customer", "cancelled": "Cancelled by the customer"}


def salon_settings(db: Session, tenant_id: UUID) -> TenantSettings:
    row = db.get(TenantSettings, tenant_id)
    if not row:  # defaults, not saved until the owner changes something
        row = TenantSettings(tenant_id=tenant_id, online_booking=False, booking_notice_hours=2, booking_window_days=60,
                             change_notice_hours=12, customer_emails=True, reminder_hours=24, loyalty_spend=Decimal(0), point_value=Decimal(0),
                             listed=True, guest_booking=False, staff_see_phones=False)
    return row


def _signature(appointment_id: UUID) -> str:
    digest = hmac.new(settings.jwt_secret.encode(), f"manage-appointment:{appointment_id}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=")


def manage_token(appointment_id: UUID) -> str:
    """A link secret for one appointment. Nothing is stored, so it can be put in every message."""
    return f"{appointment_id}.{_signature(appointment_id)}"


def read_manage_token(token: str) -> UUID | None:
    identifier, _, signature = token.partition(".")
    try:
        appointment_id = UUID(identifier)
    except ValueError:
        return None
    return appointment_id if hmac.compare_digest(signature.encode(), _signature(appointment_id).encode()) else None


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _add(db: Session, row: Appointment, kind: str, recipient: str, salon: str, subject: str, body: str) -> None:
    db.add(Notification(tenant_id=row.tenant_id, appointment_id=row.id, kind=kind, for_start=row.starts_at,
                        recipient=recipient, sender_name=_one_line(salon)[:200], subject=_one_line(subject)[:300],
                        body=body))


def _day(row: Appointment, branch: Branch) -> str:
    start = as_utc(row.starts_at).astimezone(branch_zone(branch))
    return f"{start:%A} {start.day} {start:%B %Y}, {start:%H:%M}"


def facts(db: Session, row: Appointment) -> whatsapp_messages.Facts:
    branch = db.get(Branch, row.branch_id)
    return whatsapp_messages.Facts(
        salon=db.get(Tenant, row.tenant_id).name, customer=db.get(Customer, row.customer_id).full_name,
        day=_day(row, branch), services=", ".join(line.name for line in row.lines),
        staff=db.get(Staff, row.staff_id).full_name,
        place=", ".join(filter(None, (branch.name, branch.address, branch.city))), link=manage_token(row.id))


def queue(db: Session, row: Appointment, kind: str, by_customer: bool = False) -> None:
    """Add the messages to the customer and the staff member, or with by_customer the alert to the salon."""
    if not by_customer:
        whatsapp_messages.queue(db, row, kind, facts(db, row))
        if kind in ALERTS:
            whatsapp_messages.alert_staff(db, row, kind, facts(db, row))
    queue_email(db, row, kind, by_customer)


def queue_email(db: Session, row: Appointment, kind: str, by_customer: bool = False) -> None:
    options = salon_settings(db, row.tenant_id)
    customer, branch = db.get(Customer, row.customer_id), db.get(Branch, row.branch_id)
    salon, staff = db.get(Tenant, row.tenant_id).name, db.get(Staff, row.staff_id).full_name
    end = as_utc(row.ends_at).astimezone(branch_zone(branch))
    day = _day(row, branch)
    details = [f"When: {day} to {end:%H:%M} ({branch.timezone_id})",
               f"Services: {', '.join(line.name for line in row.lines)}", f"With: {staff}"]
    if by_customer:
        if options.alert_email:
            _add(db, row, "alert", options.alert_email, salon, f"{ALERTS[kind]}: {customer.full_name}, {day}", "\n".join([
                f"{ALERTS[kind]}.", "", f"Customer: {customer.full_name}", f"Phone: {customer.phone or '-'}",
                *details, f"Branch: {branch.name}"]))
        return
    recipient = row.contact_email or customer.email
    if not (options.customer_emails and customer.email_updates and recipient):
        return
    where = ", ".join(filter(None, (branch.name, branch.address, branch.city)))
    body = [f"Hello {customer.full_name if not row.contact_email else 'there'},", "", OPENINGS[kind], "", *details,
            f"Where: {where}"]
    if kind != "cancelled":
        body += ["", "Give 1 to 5 stars here:" if kind == "review" else "To see, move or cancel this appointment:",
                 f"{settings.public_url.rstrip('/')}/manage/{manage_token(row.id)}"]
    if branch.phone:
        body += ["", f"Questions? Call us on {branch.phone}."]
    _add(db, row, kind, recipient, salon, SUBJECTS[kind].format(salon=salon, day=day), "\n".join([*body, "", salon]))


def queue_account_email(db: Session, recipient: str, subject: str, lines: list[str]) -> None:
    """Verification and password emails. They are not tied to a salon."""
    db.add(Notification(kind="account", recipient=recipient, sender_name=settings.app_name, subject=subject,
                        body="\n".join(["Hello,", "", *lines, "", settings.app_name])))


def queue_reminders(db: Session) -> None:
    """Remind once per start time. Someone who booked inside the reminder period is not reminded."""
    now = utc_now()
    rows = db.query(Appointment).filter(
        Appointment.status.in_(("booked", "confirmed")), Appointment.starts_at > now,
        Appointment.starts_at <= now + timedelta(hours=168),
    ).all()
    for row in rows:
        ahead = timedelta(hours=salon_settings(db, row.tenant_id).reminder_hours)
        remind_at = as_utc(row.starts_at) - ahead
        if not ahead or remind_at > now or as_utc(row.created_at) > remind_at:
            continue
        for table, add in ((Notification, lambda: queue_email(db, row, "reminder")),
                           (WhatsAppMessage, lambda: whatsapp_messages.queue(db, row, "reminder", facts(db, row)))):
            told = db.query(table.kind, table.created_at).filter(
                table.appointment_id == row.id, table.for_start == row.starts_at).all()
            if any(kind == "reminder" or (kind == "moved" and as_utc(at) > remind_at) for kind, at in told):
                continue
            try:
                with db.begin_nested():
                    add()
            except IntegrityError:
                pass  # another worker added it first
    db.commit()


def clean_up(db: Session) -> None:
    """Remove sign-in tokens and email links that stopped working a week ago."""
    old = utc_now() - timedelta(days=7)
    for table in (RefreshToken, EmailToken):
        db.query(table).filter(table.expires_at < old).delete(synchronize_session=False)
    db.commit()


def send_email(sender_name: str, recipient: str, subject: str, body: str) -> None:
    address = settings.smtp_from or settings.smtp_user
    message = EmailMessage()
    message["From"] = formataddr((sender_name, address))
    message["To"], message["Subject"] = recipient, subject
    message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or "localhost")
    message.set_content(body)
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    with server:
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


def explain(error: Exception) -> str:
    """Short reason for the owner, without echoing what the mail server said about the password."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "The mail server refused the user name or password"
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "The mail server closed the connection. Check the user name, password, port and SMTP_SECURITY"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "The mail server refused this address"
    if isinstance(error, (TimeoutError, ConnectionError, OSError)) and not isinstance(error, smtplib.SMTPException):
        return f"Could not connect to the mail server ({type(error).__name__})"
    return f"The mail server reported a problem ({type(error).__name__})"


def _still_wanted(db: Session, message: Notification) -> bool:
    if message.kind != "reminder":
        return True
    row = db.get(Appointment, message.appointment_id)
    return row.status in ("booked", "confirmed") and as_utc(row.starts_at) == as_utc(message.for_start) > utc_now()


def send_next(db: Session, send: Sender | None) -> bool:
    """Send one due message. Returns False when there is nothing to do."""
    message = db.query(Notification).filter(
        Notification.status == "pending", Notification.next_attempt_at <= utc_now(),
    ).order_by(Notification.created_at).with_for_update(skip_locked=True).first()
    if not message:
        db.rollback()
        return False
    if not _still_wanted(db, message):
        message.status = "skipped"
    elif send is None:
        message.status, message.error = "not_sent", "Email is not set up"
        if message.kind == "account":  # on your own computer this is the only way to get the link
            log.warning("EMAIL IS NOT SET UP. This would have been sent to %s:\n%s", message.recipient, message.body)
    else:
        message.attempts += 1
        message.next_attempt_at = utc_now() + CLAIM
        db.commit()  # do not hold a lock while talking to the mail server
        try:
            send(message.sender_name, message.recipient, message.subject, message.body)
            message.status, message.sent_at, message.error = "sent", utc_now(), None
        except Exception as error:
            message.error = explain(error)
            if message.attempts > len(RETRY_AFTER) or isinstance(error, (smtplib.SMTPRecipientsRefused, ValueError)):
                message.status = "failed"
            else:
                message.next_attempt_at = utc_now() + RETRY_AFTER[message.attempts - 1]
            log.warning("Email %s was not sent: %s", message.id, message.error)
    if message.kind in ("account", "contact") and message.status != "pending":
        message.body = ""  # a secret link, or a visitor's message that is saved as an enquiry
    db.commit()
    return True


def run_once(send: Sender | None = None, reminders: bool = True) -> None:
    with SessionLocal() as db:
        if reminders:
            queue_reminders(db)
        while whatsapp_messages.send_next(db):
            pass
        while send_next(db, send):
            pass


_stop = threading.Event()
_wake = threading.Event()


def wake() -> None:
    """Send new messages now instead of at the next poll."""
    _wake.set()


def _work() -> None:
    polls = 0
    while not _stop.is_set():
        _wake.wait(POLL_SECONDS)
        _wake.clear()
        if _stop.is_set():
            return
        try:
            if polls % CLEAN_EVERY == 0:
                with SessionLocal() as db:
                    clean_up(db)
            run_once(send_email if settings.smtp_host else None, reminders=polls % REMINDER_EVERY == 0)
            polls += 1
        except Exception:
            log.exception("The message worker had a problem and will try again")


_thread: threading.Thread | None = None


def start_worker() -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_work, name="messages", daemon=True)
    _thread.start()


def stop_worker() -> None:
    """Let the message being sent finish, so a restart does not send it twice."""
    _stop.set()
    _wake.set()
    if _thread:
        _thread.join(timeout=25)
