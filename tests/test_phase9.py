"""Super admin login, managing all salons, and the contact form."""
import json

import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.main import app
from app.make_admin import make_admin
from app.models import AuditLog, Enquiry, Notification
from app.modules import contact, messages
from test_phase2 import Salon, _count, salon, tables  # noqa: F401

PASSWORD = "a-long-admin-password"


@pytest.fixture(autouse=True)
def clean():
    contact.contact_limit.calls.clear()
    with database.SessionLocal() as db:
        db.query(Notification).delete()
        db.query(Enquiry).delete()
        db.commit()


@pytest.fixture
def admin():
    with database.SessionLocal() as db:
        make_admin(db, "boss@example.com", "Boss", PASSWORD)
    return enter()


def enter(email="boss@example.com", password=PASSWORD, status=200):
    http = TestClient(app)
    reply = http.post("/api/v1/auth/admin-login", json={"email": email, "password": password})
    assert reply.status_code == status, reply.text
    if status == 200:
        http.headers["Authorization"] = f"Bearer {reply.json()['access_token']}"
    return http


def test_only_super_admins_get_in(salon, admin):
    session = admin.get("/api/v1/session").json()
    assert session["slug"] == "system-admin" and "platform.manage" in session["permissions"]
    enter(password="wrong", status=401)
    enter(email="owner@example.com", password="a-secure-password", status=401)  # a salon owner
    for path in ("summary", "enquiries", "salons"):
        salon.call("GET", f"/platform/{path}", 403)
    with database.SessionLocal() as db:
        assert make_admin(db, "boss@example.com", "Boss", PASSWORD + "2") is False
    enter(status=401)
    enter(password=PASSWORD + "2")


def test_guessing_the_admin_password_is_stopped(admin):
    for _ in range(10):
        enter(email="guess@example.com", password="x", status=401)
    enter(email="guess@example.com", password="x", status=429)


def test_admin_manages_salons(salon, admin):
    slug = f"new-{next(_count)}"
    new = {"name": "New Salon", "slug": slug, "country_code": "PK", "currency_code": "PKR", "timezone_id": "Asia/Karachi",
           "owner_email": "o@example.com", "owner_name": "Owner", "owner_password": "first-password-1"}
    assert admin.post("/api/v1/platform/salons", json=new).status_code == 201
    assert admin.post("/api/v1/platform/salons", json={**new, "slug": "system-admin"}).status_code == 409
    row = admin.get("/api/v1/platform/salons", params={"search": slug}).json()["items"][0]
    path = f"/api/v1/platform/salons/{row['id']}"
    assert admin.put(path, json={"name": "Better Name"}).status_code == 204
    assert admin.post(f"{path}/owner-password", json={"password": "second-password-2"}).status_code == 204
    login = lambda password: TestClient(app).post("/api/v1/auth/login", json={
        "tenant_slug": slug, "email": "o@example.com", "password": password}).status_code
    assert login("first-password-1") == 401 and login("second-password-2") == 200
    with database.SessionLocal() as db:
        assert "second-password" not in json.dumps([[a.old_values, a.new_values] for a in db.query(AuditLog)])
    found = admin.get("/api/v1/platform/salons", params={"search": "system"}).json()
    assert found["items"] == []  # the admin's own place is not a salon
    before = admin.get("/api/v1/platform/summary").json()
    assert admin.post(f"{path}/status", json={"status": "suspended"}).status_code == 204
    after = admin.get("/api/v1/platform/summary").json()
    assert (after["active"], after["suspended"]) == (before["active"] - 1, before["suspended"] + 1)
    assert login("second-password-2") == 401


FORM = {"name": "Sana", "phone": "0300 1234567", "salon": "Sana Beauty", "message": "Please show me a demo."}


def test_contact_form_is_saved_and_emailed(admin):
    public = TestClient(app)
    assert public.get("/api/v1/public/contact").json() == {"whatsapp": "+923002490022"}
    assert public.post("/api/v1/public/contact", json={**FORM, "name": "Sana\nBcc: x@y.z"}).status_code == 204
    box = []
    messages.run_once(lambda *mail: box.append(mail))
    (_, to, subject, body), = box
    assert to == "seller@example.com" and "\n" not in subject and "Please show me a demo." in body and "0300 1234567" in body
    row = admin.get("/api/v1/platform/enquiries").json()[0]
    assert row["message"] == FORM["message"] and admin.get("/api/v1/platform/summary").json()["new_enquiries"] == 1
    path = f"/api/v1/platform/enquiries/{row['id']}"
    assert admin.put(path, json={"status": "done"}).status_code == 204
    assert admin.get("/api/v1/platform/summary").json()["new_enquiries"] == 0
    assert admin.delete(path).status_code == 204 and admin.get("/api/v1/platform/enquiries").json() == []


def test_contact_form_refuses_misuse(admin):
    send = lambda **change: TestClient(app).post("/api/v1/public/contact", json={**FORM, **change}).status_code
    assert send(website="http://spam.example") == 204  # a robot is told nothing
    assert admin.get("/api/v1/platform/enquiries").json() == []
    assert send(phone="") == 422 and send(phone="12") == 422
    assert [send() for _ in range(3)] == [204, 204, 429]
