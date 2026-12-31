"""Automatic WhatsApp messages: their approved wording, the queue, and sending."""
import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import settings
from app.crypto import unseal
from app.models import (
    Appointment, Customer, Staff, WhatsAppAccount, WhatsAppChat, WhatsAppMessage, utc_now,
)
from app.modules.common import as_utc
from app.modules.whatsapp_link import WhatsAppError, call

log = logging.getLogger("uvicorn.error")
WINDOW = timedelta(hours=24)  # free text is only allowed this long after the customer last wrote
RETRY_AFTER = [timedelta(minutes=m) for m in (1, 5, 30, 120)]
CLAIM = timedelta(minutes=5)

# {{1}} name, {{2}} salon, {{3}} day and time, {{4}} services, {{5}} staff member, {{6}} place
TEXTS = {
    "en": {
        "booked": "Hello {{1}}, your appointment at {{2}} is booked for {{3}}.\nServices: {{4}}\nWith: {{5}}\nWhere: {{6}}\nWe look forward to seeing you.",
        "moved": "Hello {{1}}, your appointment at {{2}} has a new time: {{3}}.\nServices: {{4}}\nWith: {{5}}\nWhere: {{6}}\nWe look forward to seeing you.",
        "cancelled": "Hello {{1}}, your appointment at {{2}} on {{3}} is cancelled.\nServices: {{4}}\nYou can reply here to book another time.",
        "reminder": "Hello {{1}}, this is a reminder of your appointment at {{2}} on {{3}}.\nServices: {{4}}\nWith: {{5}}\nWhere: {{6}}\nReply here if you need to change it.",
        "review": "Hello {{1}}, thank you for visiting {{2}} on {{3}}. Please tell us how it went. It takes less than a minute.",
        "staff": "Hello {{1}}, there is a change in your schedule: {{2}}.\nCustomer: {{3}}\nWhen: {{4}}\nServices: {{5}}\nPlease check your day before you start.",
    },
    "ur": {
        "booked": "السلام علیکم {{1}}، {{2}} میں آپ کی بکنگ ہو گئی ہے: {{3}}۔\nسروس: {{4}}\nاسٹاف: {{5}}\nپتہ: {{6}}\nہم آپ کے منتظر ہیں۔",
        "moved": "السلام علیکم {{1}}، {{2}} میں آپ کی بکنگ کا نیا وقت: {{3}}۔\nسروس: {{4}}\nاسٹاف: {{5}}\nپتہ: {{6}}\nہم آپ کے منتظر ہیں۔",
        "cancelled": "السلام علیکم {{1}}، {{2}} میں آپ کی بکنگ منسوخ ہو گئی ہے: {{3}}۔\nسروس: {{4}}\nنئے وقت کے لیے یہیں جواب دیں۔",
        "reminder": "السلام علیکم {{1}}، {{2}} میں آپ کی بکنگ کی یاد دہانی: {{3}}۔\nسروس: {{4}}\nاسٹاف: {{5}}\nپتہ: {{6}}\nوقت بدلنا ہو تو یہیں جواب دیں۔",
        "review": "السلام علیکم {{1}}، {{2}} آنے کا شکریہ۔ آپ کی وزٹ: {{3}}۔ براہ کرم بتائیں کہ آپ کا تجربہ کیسا رہا۔",
        "staff": "السلام علیکم {{1}}، آپ کے شیڈول میں تبدیلی: {{2}}۔\nگاہک: {{3}}\nوقت: {{4}}\nسروس: {{5}}\nکام شروع کرنے سے پہلے اپنا دن دیکھ لیں۔",
    },
}
USES = {"booked": 6, "moved": 6, "cancelled": 4, "reminder": 6, "review": 3, "staff": 5}  # how many values each needs
EXAMPLES = ("Ayesha", "Rose Salon", "Friday 5 March 2027, 15:00", "Haircut", "Hina", "Main branch, Clifton")
STAFF_EXAMPLES = ("Hina", "new appointment", "Ayesha", "Friday 5 March 2027, 15:00", "Haircut")
BUTTONS = {"en": {"booked": "See or change", "moved": "See or change", "reminder": "See or change", "review": "Rate your visit"},
           "ur": {"booked": "دیکھیں یا بدلیں", "moved": "دیکھیں یا بدلیں", "reminder": "دیکھیں یا بدلیں", "review": "ریٹنگ دیں"}}
CHANGES = {"en": {"booked": "new appointment", "moved": "appointment moved", "cancelled": "appointment cancelled"},
           "ur": {"booked": "نئی بکنگ", "moved": "بکنگ کا وقت بدل گیا", "cancelled": "بکنگ منسوخ"}}


@dataclass(frozen=True)
class Facts:
    """What a message about one appointment can say."""

    salon: str
    customer: str
    day: str
    services: str
    staff: str
    place: str
    link: str  # secret for the customer's own page


def template_name(kind: str) -> str:
    return f"salon_{kind}_v1"


def template_definition(kind: str, language: str) -> dict:
    """What Meta reviews. Changing a text needs a new version in template_name."""
    examples = STAFF_EXAMPLES if kind == "staff" else EXAMPLES[:USES[kind]]
    parts: list[dict] = [{"type": "BODY", "text": TEXTS[language][kind], "example": {"body_text": [list(examples)]}}]
    if label := BUTTONS[language].get(kind):
        base = f"{settings.public_url.rstrip('/')}/manage/"
        parts.append({"type": "BUTTONS", "buttons": [
            {"type": "URL", "text": label, "url": base + "{{1}}", "example": [base + "example"]}]})
    return {"name": template_name(kind), "language": language, "category": "UTILITY", "components": parts}


def account(db: Session, tenant_id: UUID) -> WhatsAppAccount | None:
    row = db.get(WhatsAppAccount, tenant_id)
    return row if row and row.enabled else None


def _clean(value: str) -> str:
    return " ".join(value.split())[:400] or "-"  # WhatsApp refuses line breaks and empty values


def _add_template(db: Session, row: WhatsAppAccount, chat: WhatsAppChat, kind: str, values: list[str],
                  link: str | None, appointment: Appointment) -> None:
    values = [_clean(value) for value in values]
    body = TEXTS[row.language][kind]
    for number, value in enumerate(values, 1):
        body = body.replace("{{%d}}" % number, value)
    parts: list[dict] = [{"type": "body", "parameters": [{"type": "text", "text": value} for value in values]}]
    if link and kind in BUTTONS[row.language]:
        parts.append({"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": link}]})
    db.add(WhatsAppMessage(
        tenant_id=row.tenant_id, chat_id=chat.id, kind=kind, body=body, status="queued", appointment_id=appointment.id,
        for_start=appointment.starts_at,
        template={"name": template_name(kind), "language": {"code": row.language}, "components": parts}))


def chat_for_phone(db: Session, tenant_id: UUID, phone: str, name: str, customer: Customer | None = None) -> WhatsAppChat:
    """Find or start the conversation with one number."""
    digits = phone.lstrip("+")
    chat = db.query(WhatsAppChat).filter(WhatsAppChat.tenant_id == tenant_id, WhatsAppChat.wa_id == digits).first()
    if not chat:
        chat = WhatsAppChat(tenant_id=tenant_id, wa_id=digits, name=name[:200], unread=0, opted_out=False)
        db.add(chat)
    if customer and chat.customer_id != customer.id:
        chat.customer_id = customer.id
        chat.name = customer.full_name
    db.flush()
    return chat


def queue(db: Session, row: Appointment, kind: str, facts: Facts) -> None:
    """Tell the customer, if the salon uses this and the customer agreed."""
    link = account(db, row.tenant_id)
    customer = db.get(Customer, row.customer_id)
    phone = row.contact_whatsapp or (customer.phone if customer.whatsapp_updates else None)
    if not (link and link.customer_messages and phone):
        return
    known = customer if phone == customer.phone else None
    chat = chat_for_phone(db, row.tenant_id, phone, customer.full_name, known)
    if chat.opted_out:
        return
    values = [facts.customer, facts.salon, facts.day, facts.services, facts.staff, facts.place][:USES[kind]]
    _add_template(db, link, chat, kind, values, facts.link, row)


def alert_staff(db: Session, row: Appointment, change: str, facts: Facts, person: Staff | None = None) -> None:
    """Tell the person doing the work. The customer's phone number is left out."""
    link = account(db, row.tenant_id)
    person = person or db.get(Staff, row.staff_id)
    if not (link and link.staff_alerts and person.whatsapp_alerts and person.phone and person.active):
        return
    chat = chat_for_phone(db, row.tenant_id, person.phone, person.full_name)
    if not chat.opted_out:
        _add_template(db, link, chat, "staff", [person.full_name, CHANGES[link.language][change], facts.customer, facts.day,
                                                facts.services], None, row)


def window_open(chat: WhatsAppChat) -> bool:
    return bool(chat.last_inbound_at) and utc_now() - as_utc(chat.last_inbound_at) < WINDOW


def _still_wanted(db: Session, message: WhatsAppMessage) -> bool:
    if message.kind != "reminder":
        return True
    row = db.get(Appointment, message.appointment_id)
    return row.status in ("booked", "confirmed") and as_utc(row.starts_at) == as_utc(message.for_start) > utc_now()


def _payload(message: WhatsAppMessage, chat: WhatsAppChat) -> dict:
    address = {"to": chat.wa_id} if chat.wa_id else {"recipient": chat.user_id}
    content = ({"type": "template", "template": message.template} if message.template
               else {"type": "text", "text": {"body": message.body, "preview_url": False}})
    return {"messaging_product": "whatsapp", "recipient_type": "individual", **address, **content}


def send_next(db: Session) -> bool:
    """Send one due message. Returns False when there is nothing to do."""
    message = db.query(WhatsAppMessage).filter(
        WhatsAppMessage.status == "queued", WhatsAppMessage.next_attempt_at <= utc_now(),
    ).order_by(WhatsAppMessage.created_at).with_for_update(skip_locked=True).first()
    if not message:
        db.rollback()
        return False
    chat, row = db.get(WhatsAppChat, message.chat_id), account(db, message.tenant_id)
    token = unseal(row.token) if row else None
    if not _still_wanted(db, message):
        message.status = "skipped"
    elif not token:
        message.status = "failed"
        message.error = "The saved token can no longer be read. Paste it again" if row else "WhatsApp is switched off"
    else:
        message.attempts += 1
        message.next_attempt_at = utc_now() + CLAIM
        db.commit()  # do not hold a lock while talking to WhatsApp
        try:
            reply = call(token, "POST", f"{row.phone_number_id}/messages", json=_payload(message, chat))
            message.wamid = str((reply.get("messages") or [{}])[0].get("id") or "")[:200] or None
            message.status, message.error, row.last_error = "sent", None, None
            message.template = None  # it holds the customer's private link
        except WhatsAppError as error:
            message.error = str(error)[:300]
            if error.code in (190, 10, 200, 131031, 131042, 133010):
                row.last_error = message.error
            if error.retry and message.attempts <= len(RETRY_AFTER):
                message.next_attempt_at = utc_now() + RETRY_AFTER[message.attempts - 1]
            else:
                message.status, message.template = "failed", None
            log.warning("WhatsApp message %s was not sent: %s", message.id, message.error)
    db.commit()
    return True
