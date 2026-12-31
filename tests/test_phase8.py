"""WhatsApp, staff members' own screens, leave requests, and the checks for running on the internet."""
import hashlib
import hmac
import json
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.config import Settings, production_problems, settings
from app.main import app
from app.models import Appointment, AuditLog, RefreshToken, WhatsAppAccount, WhatsAppChat, WhatsAppMessage, utc_now
from app.modules import messages, online, whatsapp_messages
from test_online import SETTINGS, details, shift_start
from test_phase2 import DAY, Salon, _count, on_postgres, salon, tables  # noqa: F401
from test_phase5 import PASSWORD, member

SECRET, TOKEN = "meta-app-secret-123", "EAAG-private-token"


class Meta:
    """A stand-in for WhatsApp's own server."""

    def __init__(self):
        self.sent, self.templates, self.refuse, self.numbers = [], [], [], {}
        meta = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, data, status=200, kind="application/json"):
                body = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def answer(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                path = self.path.split("?")[0].strip("/").split("/")
                if self.headers["Authorization"] != f"Bearer {TOKEN}":
                    return self.reply({"error": {"code": 190, "message": "bad token"}}, 401)
                if path[-1] == "phone_numbers":
                    return self.reply({"data": [{"id": n, "display_phone_number": "+92 300 0000000"}
                                                for n in meta.numbers.get(path[0], [])]})
                if path[-1] == "messages":
                    if meta.refuse:
                        code = meta.refuse.pop(0)
                        return self.reply({"error": {"code": code}}, 503 if code == 2 else 400)
                    meta.sent.append(body)
                    return self.reply({"messages": [{"id": f"wamid.{len(meta.sent)}.{uuid4()}"}]})
                if path[-1] == "message_templates":
                    if self.command == "POST":
                        meta.templates.append({**body, "status": "PENDING"})
                        return self.reply({"id": "1"})
                    return self.reply({"data": meta.templates})
                if path[0] == "photo1":
                    return self.reply({"url": f"{meta.url}/file", "mime_type": "image/png"})
                if path[0] == "page1":
                    return self.reply({"url": f"{meta.url}/file", "mime_type": "text/html"})
                if path[0] == "file":
                    return self.reply(b"\x89PNG data", kind="image/png")
                return self.reply({"success": True})

            do_GET = do_POST = answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def meta(monkeypatch):
    server = Meta()
    monkeypatch.setattr(settings, "whatsapp_api", server.url)
    with database.SessionLocal() as db:
        db.query(WhatsAppMessage).update({"status": "skipped"})
        db.query(Appointment).update({"status": "cancelled"})
        db.commit()
    online.booking_limit.calls.clear()
    yield server
    server.server.shutdown()


def connect(salon, meta, status=200, number=None, **extra):
    salon.number = number or str(10_000_000 + next(_count))
    salon.waba = str(20_000_000 + next(_count))
    meta.numbers[salon.waba] = [salon.number]
    data = {"phone_number_id": salon.number, "waba_id": salon.waba, "token": TOKEN, "app_secret": SECRET, **extra}
    return salon.call("PUT", "/whatsapp/connection", status, json=data)


@pytest.fixture
def shop(salon, meta):
    connect(salon, meta)
    salon.customer = salon.call("PUT", f"/customers/{salon.customer['id']}", json={
        "full_name": "Ayesha", "phone": "0300 1112223", "whatsapp_updates": True})
    return salon


def deliver():
    messages.run_once(lambda *_: None)


def hook(salon, status=200, secret=SECRET, number=None, **value):
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": salon.waba, "changes": [
        {"field": "messages", "value": {"metadata": {"phone_number_id": number or salon.number}, **value}}]}]}).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    reply = TestClient(app).post("/api/v1/whatsapp/webhook", content=body, headers={"X-Hub-Signature-256": signature})
    assert reply.status_code == status, reply.text


def says(salon, text="Hi, can I come at 5?", phone="923001112223", wamid=None, name="Ayesha K", ago=0, **extra):
    message = {"id": wamid or f"in.{uuid4()}", "timestamp": str(int(time.time()) - ago), "type": "text",
               "text": {"body": text}, **({"from": phone} if phone else {}), **extra}
    contact = {"profile": {"name": name}, **({"wa_id": phone} if phone else {}),
               **({"user_id": extra["from_user_id"]} if "from_user_id" in extra else {})}
    hook(salon, messages=[message], contacts=[contact])


def rows(**filters):
    with database.SessionLocal() as db:
        return db.query(WhatsAppMessage).filter_by(**filters).order_by(WhatsAppMessage.created_at).all()


def stylist(salon, staff=None):
    email = f"stylist{next(_count)}@example.com"
    salon.call("POST", "/team", 201, json={"full_name": "Sara Khan", "email": email, "role": "stylist", "password": PASSWORD,
                                           "staff_id": (staff or salon.staff)["id"]})
    http = TestClient(app)
    token = http.post("/api/v1/auth/login", json={
        "tenant_slug": salon.login["tenant_slug"], "email": email, "password": PASSWORD}).json()["access_token"]
    http.headers["Authorization"] = f"Bearer {token}"
    return http


def test_only_the_real_owner_of_a_number_can_connect_it(salon, meta):
    assert salon.call("GET", "/whatsapp/connection")["connected"] is False
    connect(salon, meta, 502, token="wrong")
    meta_numbers = {"phone_number_id": "99999999", "waba_id": salon.waba, "token": TOKEN, "app_secret": SECRET}
    salon.call("PUT", "/whatsapp/connection", 422, json=meta_numbers)
    connect(salon, meta, 422, app_secret="")
    saved = connect(salon, meta)
    assert saved["connected"] and TOKEN not in json.dumps(saved) and SECRET not in json.dumps(saved)
    # Leaving the secrets empty keeps them.
    salon.call("PUT", "/whatsapp/connection", json={"phone_number_id": salon.number, "waba_id": salon.waba, "language": "ur"})
    other = Salon(f"other-{next(_count)}")
    connect(other, meta, 409, number=salon.number)
    with database.SessionLocal() as db:
        row = db.query(WhatsAppAccount).filter_by(phone_number_id=salon.number).one()
        assert TOKEN not in row.token and SECRET not in row.app_secret
        log = " ".join(f"{a.old_values}{a.new_values}" for a in db.query(AuditLog))
        assert TOKEN not in log and SECRET not in log
    salon.call("POST", "/whatsapp/register", 422, json={"pin": "12"})
    salon.call("POST", "/whatsapp/register", 204, json={"pin": "123456"})
    for role in ("manager", "staff"):
        assert member(salon, role)[1].get("/api/v1/whatsapp/connection").status_code == 403


def test_customer_who_agreed_gets_booking_messages(shop, meta):
    booked = shop.book("10:00")
    deliver()
    message = meta.sent[-1]
    assert message["to"] == "923001112223" and message["template"]["name"] == "salon_booked_v1"
    values = [p["text"] for p in message["template"]["components"][0]["parameters"]]
    assert values[0] == "Ayesha" and "10:00" in values[2] and len(values) == 6
    link = message["template"]["components"][1]["parameters"][0]["text"]
    assert messages.read_manage_token(link) == UUID(booked["id"])
    assert rows(appointment_id=UUID(booked["id"]))[0].template is None  # the private link is not kept
    shop.call("POST", f"/appointments/{booked['id']}/reschedule", json={"staff_id": shop.staff["id"], "local_start": f"{DAY}T12:00"})
    shop.call("POST", f"/appointments/{booked['id']}/status", json={"status": "cancelled"})
    deliver()
    assert [m["template"]["name"] for m in meta.sent] == ["salon_booked_v1", "salon_moved_v1", "salon_cancelled_v1"]


def test_no_message_without_consent(shop, meta):
    shop.call("PUT", f"/customers/{shop.customer['id']}", json={"full_name": "Ayesha", "phone": "0300 1112223"})
    shop.book("10:00")
    deliver()
    assert meta.sent == []


def test_online_customers_choose_whatsapp_themselves(shop, meta):
    shop.call("PUT", "/settings", json=SETTINGS)
    public, path = TestClient(app), f"/api/v1/public/salons/{shop.login['tenant_slug']}"
    assert public.get(path).json()["whatsapp_messages"] is True
    assert public.post(f"{path}/bookings", json=details(shop, "10:00")).status_code == 201
    deliver()
    assert meta.sent == []
    reply = public.post(f"{path}/bookings", json=details(shop, "12:00", phone="0300 5550009", whatsapp_updates=True))
    assert reply.status_code == 201, reply.text
    deliver()
    assert [m["to"] for m in meta.sent] == ["923005550009"]


def test_staff_alerts_follow_the_appointment(shop, meta):
    alerts = {"phone": "0300 7770001", "whatsapp_alerts": True}
    shop.call("PUT", f"/staff/{shop.staff['id']}", json={**shop.staff_data, **alerts})
    hina = shop.call("POST", "/staff", 201, json={**shop.staff_data, "full_name": "Hina", **alerts, "phone": "0300 7770002"})
    shop.call("PUT", f"/customers/{shop.customer['id']}", json={"full_name": "Ayesha", "phone": "0300 1112223"})
    row = shop.book("10:00")
    shop.call("POST", f"/appointments/{row['id']}/reschedule", json={"staff_id": hina["id"], "local_start": f"{DAY}T11:00"})
    deliver()
    told = [(m["to"], m["template"]["components"][0]["parameters"][1]["text"]) for m in meta.sent]
    assert told == [("923007770001", "new appointment"), ("923007770002", "appointment moved"),
                    ("923007770001", "appointment cancelled")]
    old_time = meta.sent[-1]["template"]["components"][0]["parameters"][3]["text"]
    assert "10:00" in old_time and "3001112223" not in json.dumps(meta.sent)


def test_reminder_is_sent_once_and_only_when_still_true(shop, meta):
    row, other = shop.book("10:00"), shop.book("12:00")
    deliver()
    meta.sent.clear()
    shift_start(row["id"], utc_now() + timedelta(hours=5))
    deliver()
    deliver()
    assert [m["template"]["name"] for m in meta.sent] == ["salon_reminder_v1"]
    shift_start(other["id"], utc_now() + timedelta(hours=8))
    with database.SessionLocal() as db:
        messages.queue_reminders(db)
    shop.call("POST", f"/appointments/{other['id']}/status", json={"status": "cancelled"})
    deliver()
    assert [m["template"]["name"] for m in meta.sent] == ["salon_reminder_v1", "salon_cancelled_v1"]


def test_failures_are_retried_or_explained(shop, meta):
    meta.refuse = [2]
    row = shop.book("10:00")
    deliver()
    saved = rows(appointment_id=UUID(row["id"]))[0]
    assert (saved.status, saved.attempts) == ("queued", 1) and meta.sent == []
    with database.SessionLocal() as db:
        db.query(WhatsAppMessage).filter_by(id=saved.id).update({"next_attempt_at": utc_now()})
        db.commit()
    deliver()
    assert rows(id=saved.id)[0].status == "sent" and len(meta.sent) == 1
    meta.refuse = [190]
    row = shop.book("12:00")
    deliver()
    assert rows(appointment_id=UUID(row["id"]))[0].status == "failed"
    assert "token" in shop.call("GET", "/whatsapp/connection")["last_error"]


def test_chat_with_a_customer(shop, meta):
    chat = shop.call("POST", "/whatsapp/chats", json={"customer_id": shop.customer["id"]})
    send = f"/whatsapp/chats/{chat['id']}/messages"
    assert "24 hours" in shop.call("POST", send, 409, json={"text": "Hello", "key": str(uuid4())})["detail"]
    says(shop, wamid="in.same")
    says(shop, wamid="in.same")  # WhatsApp repeats itself
    assert shop.call("GET", "/alerts") == {"unread": 1, "leave_requests": 0}
    found = shop.call("GET", "/whatsapp/chats")
    assert [(c["name"], c["unread"], c["can_write"], c["customer_id"]) for c in found] == [
        ("Ayesha", 1, True, shop.customer["id"])]
    key = str(uuid4())
    first = shop.call("POST", send, 201, json={"text": "Yes, 5 is free", "key": key})
    again = shop.call("POST", send, 201, json={"text": "Yes, 5 is free", "key": key})
    assert first["id"] == again["id"]
    deliver()
    assert [m["text"]["body"] for m in meta.sent] == ["Owner: Yes, 5 is free"]
    wamid = rows(id=UUID(first["id"]))[0].wamid
    for status in ("read", "delivered"):  # out of order
        hook(shop, statuses=[{"id": wamid, "status": status, "timestamp": "1"}])
    thread = shop.call("GET", send)
    assert [(m["mine"], m["status"]) for m in thread] == [(False, "received"), (True, "read")]
    shop.call("POST", f"/whatsapp/chats/{chat['id']}/read", 204)
    assert shop.call("GET", "/alerts")["unread"] == 0


def test_the_24_hours_count_from_when_the_customer_wrote(shop, meta):
    says(shop, ago=25 * 3600)
    chat = shop.call("GET", "/whatsapp/chats")[0]
    assert chat["can_write"] is False


def test_forged_and_misdirected_webhooks_change_nothing(shop, meta):
    hook(shop, 403, secret="guess", messages=[{"id": "x", "from": "923001112223", "type": "text", "text": {"body": "hi"}}])
    other = Salon(f"other-{next(_count)}")
    connect(other, meta, app_secret="another-secret")
    # Signed with one salon's secret but naming another salon's number.
    hook(shop, 403, number=other.number, messages=[{"id": "x", "from": "923001112223", "type": "text", "text": {"body": "hi"}}])
    assert other.call("GET", "/whatsapp/chats") == shop.call("GET", "/whatsapp/chats") == []
    public = TestClient(app)
    for junk in (b"", b"[]", b"{}", b'{"entry":[{"changes":[{"field":"messages","value":3}]}]}', b'{"entry":[1]}'):
        assert public.post("/api/v1/whatsapp/webhook", content=junk).status_code == 400
    assert public.post("/api/v1/whatsapp/webhook", content=b"x" * 4_100_000).status_code == 413
    token = shop.call("GET", "/whatsapp/connection")["verify_token"]
    ask = {"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "42"}
    assert public.get("/api/v1/whatsapp/webhook", params=ask).text == "42"
    assert public.get("/api/v1/whatsapp/webhook", params={**ask, "hub.verify_token": "é"}).status_code == 403


def test_conversations_stay_inside_the_salon(shop, meta):
    says(shop)
    other = Salon(f"other-{next(_count)}")
    connect(other, meta)
    chat = shop.call("GET", "/whatsapp/chats")[0]
    message = shop.call("GET", f"/whatsapp/chats/{chat['id']}/messages")[0]
    assert other.call("GET", "/whatsapp/chats") == []
    for method, path, body in (
        ("GET", f"/whatsapp/chats/{chat['id']}", None), ("GET", f"/whatsapp/chats/{chat['id']}/messages", None),
        ("POST", f"/whatsapp/chats/{chat['id']}/messages", {"text": "x", "key": str(uuid4())}),
        ("POST", f"/whatsapp/chats/{chat['id']}/read", None), ("GET", f"/whatsapp/messages/{message['id']}/media", None),
        ("PUT", f"/whatsapp/chats/{chat['id']}/customer", {"customer_id": other.customer["id"]}),
        ("POST", "/whatsapp/chats", {"customer_id": shop.customer["id"]}),
    ):
        other.call(method, path, 404, json=body)
    shop.call("PUT", f"/whatsapp/chats/{chat['id']}/customer", 404, json={"customer_id": other.customer["id"]})


def test_stop_ends_automatic_messages_and_start_allows_them(shop, meta):
    says(shop, "STOP")
    shop.book("10:00")
    deliver()
    assert meta.sent == [] and shop.call("GET", "/whatsapp/chats")[0]["opted_out"]
    says(shop, " start ")
    shop.book("12:00")
    deliver()
    assert len(meta.sent) == 1


def test_hidden_numbers_join_the_same_conversation(shop, meta):
    says(shop, "from a hidden number", phone=None, from_user_id="PK.abc123", name="Mystery")
    chat = shop.call("GET", "/whatsapp/chats")[0]
    assert (chat["name"], chat["phone"], chat["customer_id"]) == ("Mystery", None, None)
    shop.call("POST", f"/whatsapp/chats/{chat['id']}/messages", 201, json={"text": "Hello", "key": str(uuid4())})
    deliver()
    assert meta.sent[-1]["recipient"] == "PK.abc123" and "to" not in meta.sent[-1]
    says(shop, "known now", phone="923001112223")
    assert len(shop.call("GET", "/whatsapp/chats")) == 2
    says(shop, "both", phone="923001112223", from_user_id="PK.abc123")
    joined = shop.call("GET", "/whatsapp/chats")
    assert len(joined) == 1 and joined[0]["customer_id"] == shop.customer["id"]
    assert len(shop.call("GET", f"/whatsapp/chats/{joined[0]['id']}/messages")) == 4


def test_photos_open_and_risky_files_only_download(shop, meta):
    says(shop, type="image", image={"id": "photo1", "mime_type": "image/png", "caption": "like this"})
    says(shop, type="document", document={"id": "page1", "mime_type": "text/html", "filename": "a.html"})
    chat = shop.call("GET", "/whatsapp/chats")[0]
    photo, page = shop.call("GET", f"/whatsapp/chats/{chat['id']}/messages")
    assert photo["body"] == "[Photo] like this" and photo["media_type"] == "image/png"
    reply = shop.http.get(f"/api/v1/whatsapp/messages/{photo['id']}/media")
    assert reply.content == b"\x89PNG data" and reply.headers["content-type"] == "image/png"
    reply = shop.http.get(f"/api/v1/whatsapp/messages/{page['id']}/media")
    assert reply.headers["content-type"] == "application/octet-stream" and "attachment" in reply.headers["content-disposition"]


def test_templates_need_https_and_are_created_once(shop, meta, monkeypatch):
    shop.call("POST", "/whatsapp/templates", 409)
    monkeypatch.setattr(settings, "public_url", "https://book.example.com")
    states = shop.call("POST", "/whatsapp/templates")
    assert {s["status"] for s in states} == {"pending"} and len(states) == 6
    shop.call("POST", "/whatsapp/templates")
    assert len(meta.templates) == 6
    assert meta.templates[0]["components"][1]["buttons"][0]["url"] == "https://book.example.com/manage/{{1}}"
    for language, texts in whatsapp_messages.TEXTS.items():
        for kind, text in texts.items():
            count = whatsapp_messages.USES[kind]
            assert all("{{%d}}" % n in text for n in range(1, count + 1)) and "{{%d}}" % (count + 1) not in text
            assert not text.startswith("{{") and not text.rstrip(".۔").endswith("}}"), (language, kind)


def test_stylist_sees_only_their_own_work(shop, meta):
    other = shop.call("POST", "/staff", 201, json={**shop.staff_data, "full_name": "Hina"})
    zoya = shop.call("POST", "/customers", 201, json={"full_name": "Zoya", "phone": "0300 9998887"})
    mine = shop.book("10:00")
    theirs = shop.book("10:00", staff_id=other["id"], customer_id=zoya["id"])
    says(shop)
    says(shop, phone="923009998887", name="Z")
    http = stylist(shop)
    session = http.get("/api/v1/session").json()
    assert (session["roles"], session["permissions"], session["staff_id"]) == (["stylist"], ["own.work"], shop.staff["id"])
    day = http.get("/api/v1/my/day", params={"day": DAY}).json()
    assert [(a["id"], a["customer_name"], a["customer_phone"]) for a in day["appointments"]] == [(mine["id"], "Ayesha", None)]
    assert "cancelled" not in day["appointments"][0]["next_statuses"]
    status = f"/api/v1/my/appointments/{{}}/status"
    assert http.post(status.format(theirs["id"]), json={"status": "confirmed"}).status_code == 404
    assert http.post(status.format(mine["id"]), json={"status": "cancelled"}).status_code == 422
    assert http.post(status.format(mine["id"]), json={"status": "confirmed"}).json()["status"] == "confirmed"
    chats = http.get("/api/v1/whatsapp/chats").json()
    assert [(c["name"], c["phone"]) for c in chats] == [("Ayesha", None)]
    assert http.get("/api/v1/whatsapp/chats", params={"search": "9998887"}).json() == []
    assert http.get("/api/v1/alerts").json()["unread"] == 1
    hidden = next(c["id"] for c in shop.call("GET", "/whatsapp/chats") if c["name"] == "Zoya")
    assert http.get(f"/api/v1/whatsapp/chats/{hidden}/messages").status_code == 404
    reply = http.post(f"/api/v1/whatsapp/chats/{chats[0]['id']}/messages", json={"text": "See you", "key": str(uuid4())})
    assert reply.json()["body"] == "Sara: See you"
    for path in ("/customers", "/staff", "/reports/summary", "/team", "/settings", "/dashboard", "/leave", "/branches", "/audit",
                 f"/appointments?branch_id={shop.branch['id']}&day={DAY}", "/whatsapp/connection"):
        assert http.get(f"/api/v1{path}").status_code in (403, 404), path
    assert http.post("/api/v1/whatsapp/chats", json={"customer_id": zoya["id"]}).status_code == 403
    shop.call("PUT", "/settings", json={**SETTINGS, "staff_see_phones": True})
    assert http.get("/api/v1/my/day", params={"day": DAY}).json()["appointments"][0]["customer_phone"] == "+923001112223"


def test_login_must_belong_to_a_staff_member_of_the_salon(salon):
    other = Salon(f"other-{next(_count)}")
    new = {"full_name": "Sara", "email": f"s{next(_count)}@example.com", "role": "stylist", "password": PASSWORD}
    salon.call("POST", "/team", 422, json=new)
    salon.call("POST", "/team", 404, json={**new, "staff_id": other.staff["id"]})
    made = salon.call("POST", "/team", 201, json={**new, "staff_id": salon.staff["id"]})
    assert made["staff_id"] == salon.staff["id"]
    salon.call("POST", "/team", 409, json={**new, "email": "second@example.com", "staff_id": salon.staff["id"]})
    salon.call("GET", "/my/day", 409)  # the owner's login is not linked to anyone


def test_leave_is_asked_for_and_approved(salon):
    http = stylist(salon)
    want = {"starts_on": DAY, "ends_on": DAY, "kind": "annual", "note": "Wedding"}
    assert http.post("/api/v1/my/leave", json=want).json()["status"] == "requested"
    assert http.post("/api/v1/my/leave", json=want).status_code == 409
    assert salon.slots() != [] and salon.call("GET", "/alerts")["leave_requests"] == 1
    salon.book("10:00")
    row = salon.call("GET", "/leave")[0]
    path = f"/leave/{row['id']}/decision"
    assert http.post(f"/api/v1{path}", json={"approve": True}).status_code == 403
    assert salon.call("POST", path, json={"approve": True}) == {"affected": 1}
    salon.call("POST", path, 409, json={"approve": False})
    assert salon.slots() == [] and http.get("/api/v1/my/leave").json()[0]["status"] == "approved"
    assert http.delete(f"/api/v1/my/leave/{row['id']}").status_code == 409
    next_day = {**want, "starts_on": "2027-12-01", "ends_on": "2027-12-02"}
    second = http.post("/api/v1/my/leave", json=next_day).json()
    salon.call("POST", f"/leave/{second['id']}/decision", json={"approve": False})
    assert http.post("/api/v1/my/leave", json=next_day).status_code == 201  # may ask again


def test_staff_clock_themselves_in_and_out(salon):
    http = stylist(salon)
    assert http.get("/api/v1/my/day").json()["clocked_in_since"] is None
    assert http.post("/api/v1/my/clock").status_code == 204
    assert http.get("/api/v1/my/day").json()["clocked_in_since"]
    assert http.post("/api/v1/my/clock").status_code == 204
    assert http.get("/api/v1/my/day").json()["clocked_in_since"] is None


GOOD = dict(environment="production", database_url="postgresql+psycopg://salon:a-real-password@localhost/salon", api_docs=False,
            jwt_secret="x" * 48, public_url="https://book.example.com", cookie_secure=True, allow_registration=False,
            cors_origins="https://book.example.com", _env_file=None)


def test_unsafe_settings_do_not_start_in_production(monkeypatch):
    base = {**GOOD, "smtp_host": "", "rate_limit_per_minute": 1200}
    assert production_problems(Settings(**base)) == []
    for change in ({"jwt_secret": "short"}, {"public_url": "http://a.example"}, {"cookie_secure": False}, {"api_docs": True},
                   {"database_url": "mysql://a:long-password@h/x"}, {"cors_origins": "http://localhost:5173"}, {"rate_limit_per_minute": 0},
                   {"allow_registration": True}, {"smtp_host": "a", "smtp_security": "none"}):
        assert len(production_problems(Settings(**{**base, **change}))) == 1, change
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(RuntimeError, match="PUBLIC_URL"), TestClient(app):
        pass


def test_every_answer_has_a_reference_and_safe_headers(salon):
    reply = salon.http.get("/api/v1/session")
    assert reply.headers["x-content-type-options"] == "nosniff" and reply.headers["cache-control"] == "no-store"
    assert len(reply.headers["x-request-id"]) == 16
    long = salon.http.post("/api/v1/customers", json={"full_name": "Zara"}, headers={"X-Request-Id": "a" * 500})
    assert long.status_code == 201 and len(long.headers["x-request-id"]) == 16
    assert salon.http.post("/api/v1/customers", content=b"x" * 12_100_000).status_code == 413
    parts = (b"x" * 1_000_000 for _ in range(13))
    assert salon.http.post("/api/v1/customers", content=parts).status_code == 413
    assert salon.http.get("/health/ready").json() == {"status": "ready"}


def test_unexpected_errors_do_not_reveal_details(salon, monkeypatch):
    monkeypatch.setattr("app.modules.dashboard.utc_now", lambda: 1 / 0, raising=False)
    monkeypatch.setattr("app.modules.my.permission_codes", lambda *_: 1 / 0)
    reply = salon.http.get("/api/v1/alerts")
    assert reply.status_code == 500 and reply.headers["x-request-id"] in reply.json()["detail"]
    assert "division" not in reply.text


def test_old_sign_in_tokens_are_removed(salon):
    with database.SessionLocal() as db:
        count = db.query(RefreshToken).count()
        row = db.query(RefreshToken).first()
        row.expires_at = utc_now() - timedelta(days=8)
        db.commit()
        messages.clean_up(db)
        assert db.query(RefreshToken).count() == count - 1


@on_postgres
def test_two_workers_send_each_message_once(shop, meta):
    for at in ("09:00", "10:00", "11:00", "12:00", "13:00", "14:00"):
        shop.book(at)
    workers = [threading.Thread(target=deliver) for _ in range(4)]
    [w.start() for w in workers]
    [w.join() for w in workers]
    assert len(meta.sent) == 6
    with database.SessionLocal() as db:
        assert db.query(WhatsAppChat).filter_by(wa_id="923001112223", tenant_id=UUID(shop.call("GET", "/me")["tenant_id"])).count() == 1
