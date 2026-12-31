"""WhatsApp inbox, connection settings, and the address WhatsApp calls when a customer writes."""
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.crypto import seal, unseal
from app.database import SessionLocal, get_db
from app.dependencies import get_current_user, require_permission
from app.models import (
    Appointment, Customer, Tenant, User, WhatsAppAccount, WhatsAppChat, WhatsAppMessage, utc_now,
)
from app.modules import messages, whatsapp_messages
from app.modules.common import Input, Output, as_utc, audit, get_owned, optional_text, save
from app.modules.sessions import can
from app.modules.whatsapp_link import WhatsAppError, call, explain, media

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])
owner = require_permission("tenant.manage")
at_desk = require_permission("appointments.manage")
ORDER = ("queued", "sent", "delivered", "read")
MEDIA = {"image": "Photo", "audio": "Voice message", "video": "Video", "document": "Document", "sticker": "Sticker"}
SAFE_TO_SHOW = ("image/jpeg", "image/png", "image/webp", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/aac", "audio/amr", "video/mp4")
STOP_WORDS, START_WORDS = {"stop", "unsubscribe", "stop promotions"}, {"start", "unstop"}
MAX_WEBHOOK = 4_000_000  # WhatsApp sends up to 3 MB


# ---- Connection settings -------------------------------------------------------------------------------------------

class ConnectionInput(Input):
    phone_number_id: str = Field(pattern=r"^\d{5,30}$")
    waba_id: str = Field(pattern=r"^\d{5,30}$")
    token: optional_text(1000) = Field(default=None, description="Empty keeps the saved one")
    app_secret: optional_text(200) = Field(default=None, description="Empty keeps the saved one")
    language: Literal["en", "ur"] = "en"
    enabled: bool = True
    customer_messages: bool = True
    staff_alerts: bool = True


class ConnectionOutput(Output):
    connected: bool
    webhook_url: str
    verify_token: str
    webhook_ready: bool  # WhatsApp only calls https addresses
    needs_app_secret: bool
    phone_number_id: str = ""
    waba_id: str = ""
    display_phone: str = ""
    language: str = "en"
    enabled: bool = True
    customer_messages: bool = True
    staff_alerts: bool = True
    has_app_secret: bool = False
    last_webhook_at: datetime | None = None
    last_error: str | None = None


class TemplateState(Output):
    kind: str
    status: str
    reason: str | None
    text: str


def verify_token() -> str:
    """Typed into the Meta app once. Proves the address belongs to this server."""
    return hmac.new(settings.jwt_secret.encode(), b"whatsapp-webhook", hashlib.sha256).hexdigest()[:32]


def _connection(db: Session, user: User) -> ConnectionOutput:
    base = settings.public_url.rstrip("/")
    common = dict(webhook_url=f"{base}/api/v1/whatsapp/webhook", verify_token=verify_token(),
                  webhook_ready=base.startswith("https://"), needs_app_secret=not settings.whatsapp_app_secret)
    row = db.get(WhatsAppAccount, user.tenant_id)
    if not row:
        return ConnectionOutput(connected=False, **common)
    return ConnectionOutput(
        connected=True, **common, phone_number_id=row.phone_number_id, waba_id=row.waba_id,
        display_phone=row.display_phone, language=row.language, enabled=row.enabled,
        customer_messages=row.customer_messages, staff_alerts=row.staff_alerts, has_app_secret=bool(row.app_secret),
        last_webhook_at=as_utc(row.last_webhook_at) if row.last_webhook_at else None, last_error=row.last_error)


def _ask(work):
    try:
        return work()
    except WhatsAppError as error:
        raise HTTPException(502, str(error)) from error


@router.get("/connection", response_model=ConnectionOutput)
def get_connection(db: Session = Depends(get_db), user: User = Depends(owner)):
    return _connection(db, user)


@router.put("/connection", response_model=ConnectionOutput)
def connect(payload: ConnectionInput, request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    """Save the connection, after WhatsApp confirms that the token really controls this number."""
    row = db.get(WhatsAppAccount, user.tenant_id)
    token = payload.token or (unseal(row.token) if row else None)
    if not token:
        raise HTTPException(422, "Paste the access token")
    if not (payload.app_secret or (row and row.app_secret) or settings.whatsapp_app_secret):
        raise HTTPException(422, "Paste the app secret, so messages that pretend to come from WhatsApp are refused")
    changed = (not row or payload.token or row.phone_number_id != payload.phone_number_id
               or row.waba_id != payload.waba_id or (payload.enabled and not row.enabled))
    display = row.display_phone if row else ""
    if changed:
        numbers = _ask(lambda: call(token, "GET", f"{payload.waba_id}/phone_numbers",
                                    params={"fields": "id,display_phone_number", "limit": 100})).get("data") or []
        mine = next((n for n in numbers if str(n.get("id")) == payload.phone_number_id), None)
        if not mine:
            raise HTTPException(422, "This phone number ID does not belong to this WhatsApp account ID")
        display = str(mine.get("display_phone_number", ""))[:30]
        _ask(lambda: call(token, "POST", f"{payload.waba_id}/subscribed_apps"))  # deliver customers' messages here
    old = _connection(db, user).model_dump(mode="json", exclude={"verify_token"}) if row else None
    row = row or WhatsAppAccount(tenant_id=user.tenant_id)
    for field in ("phone_number_id", "waba_id", "language", "enabled", "customer_messages", "staff_alerts"):
        setattr(row, field, getattr(payload, field))
    row.display_phone = display
    if payload.token:
        row.token = seal(payload.token)
    if payload.app_secret:
        row.app_secret = seal(payload.app_secret)
    if changed:
        row.last_error = None
    db.add(row)
    save(db, "This WhatsApp number is already connected to another salon")
    new = _connection(db, user)
    audit(db, request, user, "update" if old else "create", "whatsapp_connection", user.tenant_id, old=old,
          new=new.model_dump(mode="json", exclude={"verify_token"}) | ({"new_token": True} if payload.token else {}))
    db.commit()
    return new


class Pin(Input):
    pin: str = Field(pattern=r"^\d{6}$")


@router.post("/register", status_code=204)
def register_number(payload: Pin, request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    """Needed once for a number that was just added to Meta. The PIN protects the number and is not stored here."""
    row, token = _account(db, user)
    _ask(lambda: call(token, "POST", f"{row.phone_number_id}/register",
                      json={"messaging_product": "whatsapp", "pin": payload.pin}))
    row.last_error = None
    audit(db, request, user, "register", "whatsapp_connection", user.tenant_id)
    db.commit()


@router.delete("/connection", status_code=204)
def disconnect(request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    """Forget the token and stop. Earlier conversations stay."""
    row = db.get(WhatsAppAccount, user.tenant_id)
    if row:
        audit(db, request, user, "delete", "whatsapp_connection", user.tenant_id, old={"phone": row.display_phone})
        db.delete(row)
        db.commit()


def _account(db: Session, user: User) -> tuple[WhatsAppAccount, str]:
    row = whatsapp_messages.account(db, user.tenant_id)
    if not row:
        raise HTTPException(409, "WhatsApp is not connected. The salon owner can connect it under Settings.")
    token = unseal(row.token)
    if not token:
        raise HTTPException(409, "The saved access token can no longer be read. Paste it again under Settings.")
    return row, token


def _templates(row: WhatsAppAccount, token: str) -> list[TemplateState]:
    reply = _ask(lambda: call(token, "GET", f"{row.waba_id}/message_templates",
                              params={"fields": "name,status,language,rejected_reason", "limit": 250}))
    found = {t.get("name"): t for t in reply.get("data") or [] if t.get("language") == row.language}
    states = []
    for kind in whatsapp_messages.USES:
        item = found.get(whatsapp_messages.template_name(kind), {})
        reason = item.get("rejected_reason")
        states.append(TemplateState(kind=kind, status=str(item.get("status", "MISSING")).lower(),
                                    reason=reason if reason and reason != "NONE" else None,
                                    text=whatsapp_messages.TEXTS[row.language][kind]))
    return states


@router.get("/templates", response_model=list[TemplateState])
def list_templates(db: Session = Depends(get_db), user: User = Depends(owner)):
    return _templates(*_account(db, user))


@router.post("/templates", response_model=list[TemplateState])
def create_templates(request: Request, db: Session = Depends(get_db), user: User = Depends(owner)):
    """Send the message wordings to Meta for approval. Only the missing ones."""
    row, token = _account(db, user)
    if not settings.public_url.startswith("https://"):
        raise HTTPException(409, "Put the app online first. The messages contain a button that opens your web address.")
    for state in _templates(row, token):
        if state.status == "missing":
            _ask(lambda: call(token, "POST", f"{row.waba_id}/message_templates",
                              json=whatsapp_messages.template_definition(state.kind, row.language)))
    audit(db, request, user, "create", "whatsapp_templates", user.tenant_id, new={"language": row.language})
    db.commit()
    return _templates(row, token)


# ---- Inbox ---------------------------------------------------------------------------------------------------------

class ChatOutput(Output):
    id: UUID
    name: str
    phone: str | None  # hidden from staff unless the owner allows it
    customer_id: UUID | None
    unread: int
    last_text: str | None
    last_message_at: datetime | None
    can_write: bool  # within 24 hours of the customer's last message
    opted_out: bool


class MessageOutput(Output):
    id: UUID
    mine: bool
    kind: str
    body: str
    status: str
    error: str | None
    media_type: str | None
    sender: str | None
    created_at: datetime


class ChatStart(Input):
    customer_id: UUID


class ChatLink(Input):
    customer_id: UUID


class NewMessage(Input):
    text: str = Field(min_length=1, max_length=3500)
    key: UUID


def _visible(db: Session, user: User):
    """The front desk sees every conversation. Other staff see those with people they serve."""
    query = db.query(WhatsAppChat).filter(WhatsAppChat.tenant_id == user.tenant_id)
    if can(db, user, "appointments.manage"):
        return query
    if not (user.staff_id and can(db, user, "own.work")):
        raise HTTPException(403, "Your login cannot open WhatsApp messages")
    now = utc_now()
    mine = db.query(Appointment.customer_id).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.staff_id == user.staff_id,
        Appointment.status.not_in(("cancelled", "no_show")),
        Appointment.starts_at > now - timedelta(days=30), Appointment.starts_at < now + timedelta(days=90))
    return query.filter(WhatsAppChat.customer_id.in_(mine))


def see_phones(db: Session, user: User) -> bool:
    return can(db, user, "customers.manage") or messages.salon_settings(db, user.tenant_id).staff_see_phones


def _chat_output(chat: WhatsAppChat, phones: bool) -> ChatOutput:
    return ChatOutput(
        id=chat.id, name=chat.customer.full_name if chat.customer else chat.name,
        phone=f"+{chat.wa_id}" if phones and chat.wa_id else None, customer_id=chat.customer_id, unread=chat.unread,
        last_text=chat.last_text, last_message_at=as_utc(chat.last_message_at) if chat.last_message_at else None,
        can_write=whatsapp_messages.window_open(chat), opted_out=chat.opted_out)


def _open(db: Session, user: User, chat_id: UUID) -> WhatsAppChat:
    chat = _visible(db, user).filter(WhatsAppChat.id == chat_id).first()
    if not chat:
        raise HTTPException(404, "Conversation not found")
    return chat


def unread_count(db: Session, user: User) -> int:
    return _visible(db, user).filter(WhatsAppChat.unread > 0).count()


@router.get("/chats", response_model=list[ChatOutput])
def list_chats(search: str = Query(default="", max_length=100), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    query, phones = _visible(db, user).filter(WhatsAppChat.last_message_at.is_not(None)), see_phones(db, user)
    if text := search.strip():
        query = query.outerjoin(Customer, Customer.id == WhatsAppChat.customer_id)
        terms = [WhatsAppChat.name.icontains(text, autoescape=True), Customer.full_name.icontains(text, autoescape=True)]
        digits = "".join(c for c in text if c.isdigit()).lstrip("0")
        if phones and len(digits) >= 3:
            terms.append(WhatsAppChat.wa_id.contains(digits))
        query = query.filter(or_(*terms))
    return [_chat_output(chat, phones) for chat in query.order_by(WhatsAppChat.last_message_at.desc()).limit(100)]


@router.post("/chats", response_model=ChatOutput)
def start_chat(payload: ChatStart, db: Session = Depends(get_db), user: User = Depends(at_desk)):
    """Open the conversation with a customer, to read it or answer."""
    customer = get_owned(db, Customer, payload.customer_id, user.tenant_id, "Customer")
    chat = db.query(WhatsAppChat).filter(WhatsAppChat.tenant_id == user.tenant_id,
                                         WhatsAppChat.customer_id == customer.id).order_by(
        WhatsAppChat.last_message_at.desc().nulls_last()).first()
    if not chat:
        if not customer.phone:
            raise HTTPException(422, "Add this customer's phone number first")
        chat = whatsapp_messages.chat_for_phone(db, user.tenant_id, customer.phone, customer.full_name, customer)
        db.commit()
    return _chat_output(_open(db, user, chat.id), see_phones(db, user))


@router.get("/chats/{chat_id}", response_model=ChatOutput)
def get_chat(chat_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _chat_output(_open(db, user, chat_id), see_phones(db, user))


@router.put("/chats/{chat_id}/customer", response_model=ChatOutput)
def link_customer(chat_id: UUID, payload: ChatLink, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(at_desk)):
    chat = _open(db, user, chat_id)
    customer = get_owned(db, Customer, payload.customer_id, user.tenant_id, "Customer")
    old, chat.customer_id = {"customer_id": chat.customer_id}, customer.id
    audit(db, request, user, "link", "whatsapp_chat", chat.id, old=old, new={"customer_id": customer.id})
    db.commit()
    db.refresh(chat)
    return _chat_output(chat, True)


@router.get("/chats/{chat_id}/messages", response_model=list[MessageOutput])
def list_messages(chat_id: UUID, before: datetime | None = None, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """The latest 50, oldest first. Pass the first one's created_at to go further back."""
    chat = _open(db, user, chat_id)
    query = db.query(WhatsAppMessage, User.full_name).outerjoin(User, User.id == WhatsAppMessage.sent_by).filter(
        WhatsAppMessage.chat_id == chat.id)
    if before:
        query = query.filter(WhatsAppMessage.created_at < before)
    rows = query.order_by(WhatsAppMessage.created_at.desc()).limit(50).all()
    return [MessageOutput(id=m.id, mine=m.status != "received", kind=m.kind, body=m.body, status=m.status, error=m.error,
                          media_type=m.media_type if m.media_id else None, sender=name, created_at=as_utc(m.created_at))
            for m, name in reversed(rows)]


@router.post("/chats/{chat_id}/read", status_code=204)
def mark_read(chat_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _open(db, user, chat_id).unread = 0
    db.commit()


@router.post("/chats/{chat_id}/messages", response_model=MessageOutput, status_code=201)
def write(chat_id: UUID, payload: NewMessage, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Answer a customer. Sending the same key again does not send the message twice."""
    chat = _open(db, user, chat_id)
    _account(db, user)
    if not whatsapp_messages.window_open(chat):
        raise HTTPException(409, "WhatsApp only allows answers within 24 hours of the customer's last message")
    known = db.query(WhatsAppMessage).filter(WhatsAppMessage.tenant_id == user.tenant_id,
                                             WhatsAppMessage.request_key == payload.key).first()
    if known and (known.chat_id != chat.id or known.sent_by != user.id):
        raise HTTPException(409, "This message was already sent")
    message = known or WhatsAppMessage(tenant_id=user.tenant_id, chat_id=chat.id, kind="chat", status="queued",
                                       body=f"{user.full_name.split()[0]}: {payload.text}", request_key=payload.key,
                                       sent_by=user.id)
    if not known:
        db.add(message)
        chat.last_message_at, chat.last_text, chat.unread = utc_now(), message.body[:120], 0
        save(db, "This message was already sent")
        db.commit()
        messages.wake()
    return MessageOutput(id=message.id, mine=True, kind="chat", body=message.body, status=message.status,
                         error=message.error, media_type=None, sender=user.full_name, created_at=as_utc(message.created_at))


@router.get("/messages/{message_id}/media")
def open_media(message_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """A file the customer sent, fetched from WhatsApp when someone opens it. It is not stored here."""
    message = get_owned(db, WhatsAppMessage, message_id, user.tenant_id, "Message")
    _open(db, user, message.chat_id)
    if not message.media_id:
        raise HTTPException(404, "This message has no file")
    _, token = _account(db, user)
    db.commit()  # give the database connection back while downloading
    data, kind = _ask(lambda: media(token, message.media_id))
    kind = kind.split(";")[0].strip().lower()
    safe = kind in SAFE_TO_SHOW
    return Response(data, media_type=kind if safe else "application/octet-stream", headers={
        "Content-Disposition": "inline" if safe else 'attachment; filename="whatsapp-file"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# ---- Called by WhatsApp --------------------------------------------------------------------------------------------

@router.get("/webhook", include_in_schema=False)
def confirm_webhook(mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"),
                    challenge: str = Query(alias="hub.challenge", max_length=200)):
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), verify_token().encode()):
        raise HTTPException(403, "Wrong verify token")
    return Response(challenge, media_type="text/plain")


@router.post("/webhook", include_in_schema=False)
async def webhook(request: Request):
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_WEBHOOK:
            raise HTTPException(413, "Too large")
    await run_in_threadpool(receive, body, request.headers.get("x-hub-signature-256", ""))
    return {"status": "ok"}


def receive(body: bytes, signature: str) -> None:
    try:
        entries = json.loads(body)["entry"]
        changes = [c["value"] for e in entries for c in e.get("changes", []) if c.get("field") == "messages"]
        numbers = {str(value["metadata"]["phone_number_id"]) for value in changes}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise HTTPException(400, "Not a WhatsApp notification") from error
    genuine = False
    with SessionLocal() as db:
        accounts = {row.phone_number_id: row for row in db.query(WhatsAppAccount).filter(
            WhatsAppAccount.phone_number_id.in_(numbers))}
        for value in changes:
            row = accounts.get(str(value["metadata"]["phone_number_id"]))
            # Each salon's part is checked with that salon's own secret before anything in it is used.
            if not row or not _signed(row, body, signature):
                continue
            genuine = True
            if db.get(Tenant, row.tenant_id).status != "active":
                continue
            row.last_webhook_at = utc_now()
            for status in value.get("statuses") or []:
                _status(db, row.tenant_id, status)
            for message in value.get("messages") or []:
                _incoming(db, row.tenant_id, message, value.get("contacts") or [])
            db.commit()
    if changes and not genuine:
        raise HTTPException(403, "Wrong signature")


def _signed(row: WhatsAppAccount, body: bytes, signature: str) -> bool:
    secret = unseal(row.app_secret) if row.app_secret else settings.whatsapp_app_secret
    if not secret:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature.encode(), expected.encode())


def _status(db: Session, tenant_id: UUID, status: dict) -> None:
    message = db.query(WhatsAppMessage).filter(WhatsAppMessage.tenant_id == tenant_id,
                                               WhatsAppMessage.wamid == str(status.get("id"))).first()
    new = status.get("status")
    if not message or message.status in ("received", "read"):
        return
    if new == "failed":
        code = (status.get("errors") or [{}])[0].get("code")
        message.status, message.error = "failed", explain(code if isinstance(code, int) else None)[:300]
    elif new in ORDER and (message.status not in ORDER or ORDER.index(new) > ORDER.index(message.status)):
        message.status = new  # they can arrive out of order


def _text(message: dict) -> tuple[str, dict]:
    kind = message.get("type")
    part = message.get(kind) if isinstance(kind, str) else None
    part = part if isinstance(part, dict) else {}
    if kind == "text":
        return str(part.get("body", "")), {}
    if kind == "button":
        return str(part.get("text", "")), {}
    if kind == "interactive":
        reply = part.get("button_reply") or part.get("list_reply") or {}
        return str(reply.get("title", "")), {}
    if kind == "location":
        return f"Location: {part.get('latitude')}, {part.get('longitude')}", {}
    if kind in MEDIA:
        caption = str(part.get("caption") or part.get("filename") or "")
        return f"[{MEDIA[kind]}] {caption}".strip(), {
            "media_id": str(part.get("id", ""))[:100] or None, "media_type": str(part.get("mime_type", ""))[:100]}
    return "[This kind of message can only be opened in WhatsApp]", {}


def _find_chat(db: Session, tenant_id: UUID, wa_id: str | None, user_id: str | None, name: str) -> WhatsAppChat:
    """WhatsApp can send a phone number, a user ID, or both. Both must lead to one conversation."""
    here = db.query(WhatsAppChat).filter(WhatsAppChat.tenant_id == tenant_id)
    by_phone = here.filter(WhatsAppChat.wa_id == wa_id).first() if wa_id else None
    by_user = here.filter(WhatsAppChat.user_id == user_id).first() if user_id else None
    chat = by_phone or by_user or WhatsAppChat(tenant_id=tenant_id, name=name, unread=0, opted_out=False)
    if by_phone and by_user and by_phone.id != by_user.id:  # the number became known later
        db.query(WhatsAppMessage).filter(WhatsAppMessage.chat_id == by_user.id).update(
            {"chat_id": by_phone.id}, synchronize_session=False)
        by_phone.unread += by_user.unread
        by_phone.opted_out = by_phone.opted_out or by_user.opted_out
        by_phone.customer_id = by_phone.customer_id or by_user.customer_id
        db.delete(by_user)
        db.flush()
    chat.wa_id, chat.user_id = wa_id or chat.wa_id, user_id or chat.user_id
    if not chat.customer_id and wa_id:
        customer = db.query(Customer).filter(Customer.tenant_id == tenant_id, Customer.phone == f"+{wa_id}").first()
        chat.customer_id = customer.id if customer else None
    db.add(chat)
    db.flush()
    return chat


def _incoming(db: Session, tenant_id: UUID, message: dict, contacts: list) -> None:
    wamid = str(message.get("id") or "")[:200]
    if not wamid or message.get("type") in ("reaction", "system", "unsupported"):
        return
    if db.query(WhatsAppMessage.id).filter(WhatsAppMessage.tenant_id == tenant_id, WhatsAppMessage.wamid == wamid).first():
        return  # WhatsApp repeats a notification when it is not sure that it arrived
    wa_id = "".join(c for c in str(message.get("from") or "") if c.isdigit())[:20] or None
    user_id = str(message.get("from_user_id") or "")[:150] or None
    if not (wa_id or user_id):
        return
    contact = next((c for c in contacts if isinstance(c, dict) and (
        (wa_id and c.get("wa_id") == wa_id) or (user_id and c.get("user_id") == user_id))), {})
    name = str((contact.get("profile") or {}).get("name") or (f"+{wa_id}" if wa_id else "WhatsApp user"))[:200]
    text, extra = _text(message)
    try:
        sent_at = min(datetime.fromtimestamp(int(message["timestamp"]), UTC), utc_now())
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        sent_at = utc_now()
    # WhatsApp gives whole seconds, so messages sent quickly after each other are kept in the order they arrive.
    shown_at = utc_now() if utc_now() - sent_at < timedelta(minutes=1) else sent_at
    try:
        with db.begin_nested():
            chat = _find_chat(db, tenant_id, wa_id, user_id, name)
            db.add(WhatsAppMessage(tenant_id=tenant_id, chat_id=chat.id, kind="chat", body=text[:5000], wamid=wamid,
                                   status="received", created_at=shown_at, **extra))
            db.flush()
    except IntegrityError:  # the same notification arrived twice at the same moment; WhatsApp sends it again
        raise HTTPException(503, "Please send this again") from None
    if not chat.last_inbound_at or as_utc(chat.last_inbound_at) <= sent_at:
        chat.last_inbound_at = sent_at
        chat.last_message_at, chat.last_text = shown_at, text[:120]
    chat.unread += 1
    word = " ".join(text.lower().split())
    if word in STOP_WORDS or word in START_WORDS:
        chat.opted_out = word in STOP_WORDS
