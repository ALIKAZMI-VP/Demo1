"""Online booking, manage links and appointment emails."""
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.main import app
from app.models import Appointment, Notification
from app.modules import messages, online
from test_phase2 import DAY, Salon, _count, on_postgres, salon, tables  # noqa: F401

SETTINGS = {"online_booking": True, "booking_notice_hours": 2, "booking_window_days": 60, "change_notice_hours": 12,
            "customer_emails": True, "reminder_hours": 24, "alert_email": "desk@example.com", "guest_booking": True}


@pytest.fixture(autouse=True)
def clean():
    for limit in (online.looking, online.booking_limit):
        limit.calls.clear()
    with database.SessionLocal() as db:
        db.query(Notification).delete()
        db.query(Appointment).update({"status": "cancelled"})  # keep reminders of earlier tests out
        db.commit()


@pytest.fixture
def shop(salon):
    salon.call("PUT", "/settings", json=SETTINGS)
    salon.public = TestClient(app)
    salon.path = f"/api/v1/public/salons/{salon.login['tenant_slug']}"
    return salon


def details(shop, at="10:00", **extra):
    return {"branch_id": shop.branch["id"], "service_ids": [shop.service["id"]], "local_start": f"{DAY}T{at}",
            "full_name": "Noor Ali", "phone": "0300 5550001", "email": "Noor@example.com", **extra}


def book(shop, status=201, **extra):
    reply = shop.public.post(f"{shop.path}/bookings", json=details(shop, **extra))
    assert reply.status_code == status, reply.text
    return reply.json()


def slots(shop, day=DAY, **extra):
    return shop.public.get(f"{shop.path}/slots", params={
        "branch_id": shop.branch["id"], "day": day, "service_ids": [shop.service["id"]], **extra}).json()


def manage(shop, booking, action="", status=200, **body):
    path = f"/api/v1/public/manage/{booking['manage_token']}{action}"
    reply = shop.public.post(path, json=body) if action else shop.public.get(path)
    assert reply.status_code == status, reply.text
    return reply.json()


def sent():
    with database.SessionLocal() as db:
        return db.query(Notification).order_by(Notification.created_at).all()


def shift_start(booking_id, start):
    """Pretend an appointment was booked long ago and starts at the given moment."""
    with database.SessionLocal() as db:
        db.query(Appointment).filter(Appointment.id == UUID(booking_id)).update({
            "starts_at": start, "ends_at": start + timedelta(minutes=45), "blocked_until": start + timedelta(hours=1),
            "created_at": datetime.now(UTC) - timedelta(days=9)}, synchronize_session=False)
        db.commit()


def test_booking_is_off_until_the_owner_turns_it_on(salon):
    path = f"/api/v1/public/salons/{salon.login['tenant_slug']}"
    assert TestClient(app).get(path).status_code == TestClient(app).get("/api/v1/public/salons/nobody").status_code == 404


def test_public_page_shows_no_private_details(shop):
    shop.call("PUT", f"/staff/{shop.staff['id']}", json={**shop.staff_data, "phone": "03001112222", "email": "sara@private.example"})
    text = shop.public.get(shop.path).text
    assert "Sara" in text and "Haircut" in text
    assert not any(secret in text for secret in ("private.example", "3001112222", "Ayesha", "owner@example.com"))


def test_book_online(shop):
    assert "10:00" in slots(shop)
    booking = book(shop)
    assert (booking["local_start"], booking["staff_name"], booking["can_change"]) == (f"{DAY}T10:00", "Sara", True)
    assert "10:00" not in slots(shop)
    book(shop, 409)
    listed = shop.call("GET", "/appointments", params={"branch_id": shop.branch["id"], "day": DAY})
    assert (listed[0]["source"], listed[0]["customer_phone"]) == ("online", "+923005550001")
    to_customer, alert = sorted(sent(), key=lambda m: m.kind == "alert")
    assert to_customer.recipient == "noor@example.com" and booking["manage_token"] in to_customer.body
    assert alert.recipient == "desk@example.com" and booking["manage_token"] not in alert.body


def test_known_phone_number_does_not_reveal_or_change_the_customer(shop):
    shop.call("PUT", f"/customers/{shop.customer['id']}", json={
        "full_name": "Ayesha Private", "phone": "03005550001", "email": "ayesha@example.com"})
    booking = book(shop)
    assert "Ayesha" not in str(booking)
    message = next(m for m in sent() if m.kind == "booked")
    assert message.recipient == "noor@example.com" and "Ayesha" not in message.body
    saved = shop.call("GET", "/customers", params={"search": "Ayesha Private"})["items"][0]
    assert saved["email"] == "ayesha@example.com"
    listed = shop.call("GET", "/appointments", params={"branch_id": shop.branch["id"], "day": DAY})
    assert listed[0]["customer_id"] == saved["id"] and "Noor Ali" in listed[0]["notes"]


def test_limits_on_online_booking(shop):
    now = datetime.now(ZoneInfo("Asia/Karachi"))
    book(shop, 409, local_start=(now + timedelta(days=61)).strftime("%Y-%m-%dT10:00"))
    shop.call("PUT", "/settings", json={**SETTINGS, "booking_notice_hours": 168})
    assert slots(shop, day=(now + timedelta(days=3)).date().isoformat()) == []
    for at in ("09:00", "11:00", "13:00"):
        book(shop, at=at)
    book(shop, 409, at="15:00")
    for _ in range(5):
        book(shop, 409, at="15:00")
    book(shop, 429, at="15:00", phone="0300 5550002")


def test_anyone_shares_the_work_out(shop):
    shop.call("POST", "/staff", 201, json={**shop.staff_data, "full_name": "Hina"})
    names = {book(shop)["staff_name"], book(shop, phone="0300 5550002")["staff_name"]}
    assert names == {"Sara", "Hina"}
    book(shop, 409, phone="0300 5550003")


def test_customer_can_move_and_cancel(shop):
    booking = book(shop)
    assert manage(shop, booking, "/move", local_start=f"{DAY}T14:00")["local_start"] == f"{DAY}T14:00"
    manage(shop, booking, "/move", 422, local_start=f"{DAY}T03:00")
    manage(shop, booking, "/move", 422, local_start="2020-01-01T10:00")
    assert manage(shop, booking, "/cancel")["status"] == "cancelled"
    manage(shop, booking, "/cancel", 409)
    assert "14:00" in slots(shop)
    assert [m.kind for m in sent()].count("alert") == 3


def test_changes_close_before_the_appointment(shop):
    booking = book(shop)
    shift_start(booking["manage_token"].split(".")[0], datetime.now(UTC) + timedelta(hours=11))
    assert manage(shop, booking)["can_change"] is False
    manage(shop, booking, "/cancel", 409)


def test_manage_links_cannot_be_guessed(shop):
    first, second = book(shop), book(shop, at="12:00")
    swapped = first["manage_token"].split(".")[0] + "." + second["manage_token"].split(".")[1]
    for token in (swapped, first["manage_token"][:-2], "nonsense", "é.é"):
        assert shop.public.get(f"/api/v1/public/manage/{token}").status_code == 404


def test_public_booking_stays_inside_one_salon(shop):
    other = Salon(f"other-{next(_count)}")
    book(shop, 404, branch_id=other.branch["id"])
    book(shop, 404, service_ids=[other.service["id"]])
    book(shop, 409, staff_id=other.staff["id"])


def test_staff_bookings_email_customers_who_want_it(shop):
    shop.book("09:00")
    assert sent() == []  # no address
    person = {"full_name": "Ayesha", "email": "ayesha@example.com"}
    shop.call("PUT", f"/customers/{shop.customer['id']}", json=person)
    row = shop.book("11:00")
    shop.call("POST", f"/appointments/{row['id']}/reschedule", json={"staff_id": shop.staff["id"], "local_start": f"{DAY}T12:00"})
    shop.call("POST", f"/appointments/{row['id']}/status", json={"status": "cancelled"})
    assert [m.kind for m in sent()] == ["booked", "moved", "cancelled"]
    shop.call("PUT", f"/customers/{shop.customer['id']}", json={**person, "email_updates": False})
    shop.book("15:00")
    assert len(sent()) == 3


def test_reminders_go_out_once_and_only_when_still_true(shop):
    keep, dropped = (book(shop, at=at, phone=phone)["manage_token"].split(".")[0]
                     for at, phone in (("10:00", "03005550001"), ("12:00", "03005550002")))
    shift_start(keep, datetime.now(UTC) + timedelta(hours=23))
    shift_start(dropped, datetime.now(UTC) + timedelta(hours=20))
    outbox = []
    messages.run_once(lambda *mail: outbox.append(mail))
    messages.run_once(lambda *mail: outbox.append(mail))
    assert sum("Reminder" in subject for _, _, subject, _ in outbox) == 2
    with database.SessionLocal() as db:  # a queued reminder is dropped if the appointment is cancelled first
        db.query(Notification).filter(Notification.kind == "reminder").update(
            {"status": "pending", "next_attempt_at": datetime.now(UTC)})
        db.query(Appointment).filter(Appointment.id == UUID(dropped)).update({"status": "cancelled"})
        db.commit()
    outbox.clear()
    messages.run_once(lambda *mail: outbox.append(mail))
    assert len(outbox) == 1


def test_no_reminder_when_booked_at_short_notice(shop):
    booking = book(shop)
    with database.SessionLocal() as db:
        db.query(Appointment).filter(Appointment.id == UUID(booking["manage_token"].split(".")[0])).update(
            {"starts_at": datetime.now(UTC) + timedelta(hours=5), "ends_at": datetime.now(UTC) + timedelta(hours=6),
             "blocked_until": datetime.now(UTC) + timedelta(hours=6)})
        db.commit()
    messages.run_once(lambda *mail: None)
    assert "reminder" not in {m.kind for m in sent()}


def test_failed_email_is_retried_then_given_up(shop):
    book(shop)

    def broken(*_):
        raise smtplib.SMTPServerDisconnected("secret server text")

    for _ in range(6):
        messages.run_once(broken)
        with database.SessionLocal() as db:
            db.query(Notification).update({"next_attempt_at": datetime.now(UTC) - timedelta(seconds=1)})
            db.commit()
    assert {(m.status, m.attempts) for m in sent()} == {("failed", 5)}
    assert "secret" not in sent()[0].error


def test_without_a_mail_server_messages_are_saved_not_sent(shop):
    book(shop)
    messages.run_once(None)
    assert {m["status"] for m in shop.call("GET", "/settings/messages")} == {"not_sent"}
    assert shop.call("GET", "/settings")["email_ready"] is False
    shop.call("POST", "/settings/test-email", 409)


def test_names_cannot_add_email_headers(shop):
    shop.call("PUT", f"/customers/{shop.customer['id']}", json={"full_name": "A\r\nBcc: x@example.com", "phone": "03005550001"})
    book(shop)
    assert all("\n" not in m.subject and "\r" not in m.subject for m in sent())


@on_postgres
def test_simultaneous_online_bookings_only_one_wins(shop):
    online.booking_limit.count, before = 100, online.booking_limit.count
    try:
        def attempt(number):
            return TestClient(app).post(f"{shop.path}/bookings", json=details(shop, phone=f"030055500{number}")).status_code

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(attempt, range(10, 18)))
    finally:
        online.booking_limit.count = before
    assert sorted(results) == [201] + [409] * 7
