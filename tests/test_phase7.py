"""Customer accounts, email links, salon search, profiles, reviews, branch prices, leave, attendance, commissions."""
import io
import re
from datetime import timedelta
from decimal import Decimal as D
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app.database as database
from app.guard import call_limit
from app.main import app
from app.models import Customer, CustomerAccount, EmailToken, Notification, Role, Tenant, User, UserRole, utc_now
from app.modules import marketplace, messages, online
from app.modules.limits import Limit
from test_online import SETTINGS
from test_phase2 import DAY, Salon, _count, salon, tables  # noqa: F401
from test_phase5 import TODAY, member, product, sell
from test_phase6 import buy, plan, prepaid

PASSWORD = "customer-password-1"


@pytest.fixture(autouse=True)
def clean():
    for limit in (online.looking, online.booking_limit, marketplace.geocode_limit):
        limit.calls.clear()
    with database.SessionLocal() as db:
        db.query(Notification).delete()
        db.commit()


@pytest.fixture
def mail(monkeypatch):
    """Pretend a mail server is set up. Returns the emails sent so far."""
    monkeypatch.setattr("app.config.settings.smtp_host", "mail.example.com")
    box = []

    def read():
        messages.run_once(lambda name, to, subject, body: box.append((to, subject, body)))
        return box
    return read


def link(body):
    return re.search(r"/(verify|reset)#(\S+)", body)[2]


class Person:
    def __init__(self, email=None, signup=True, **extra):
        self.http = TestClient(app)
        self.email = email or f"person{next(_count)}@example.com"
        self.details = {"full_name": "Noor Ali", "email": self.email, "phone": f"+92300{next(_count):07d}",
                        "password": PASSWORD, **extra}
        if signup:
            self.use(self.call("POST", "/account/signup", json=self.details)["access_token"])

    def use(self, token):
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method, path, status=200, **kwargs):
        reply = self.http.request(method, f"/api/v1{path}", **kwargs)
        assert reply.status_code == status, reply.text
        return reply.json() if reply.content else None

    def sign_in(self, status=200, password=PASSWORD):
        reply = self.call("POST", "/account/login", status, json={"email": self.email, "password": password})
        if status == 200:
            self.use(reply["access_token"])
        return reply

    def book(self, shop, at="10:00", status=201, **extra):
        return self.call("POST", f"/public/salons/{shop.slug}/bookings", status, json={
            "branch_id": shop.branch["id"], "service_ids": [shop.service["id"]], "local_start": f"{DAY}T{at}", **extra})


@pytest.fixture
def shop(salon):
    salon.slug = salon.login["tenant_slug"]
    salon.call("PUT", "/settings", json={**SETTINGS, "guest_booking": False, "change_notice_hours": 0})
    return salon


def edit_branch(shop, status=200, **extra):
    keep = {k: v for k, v in shop.call("GET", "/branches")[0].items() if k != "id"}
    return shop.call("PUT", f"/branches/{shop.branch['id']}", status, json={**keep, **extra})


def complete(shop, booking):
    path = f"/appointments/{booking['manage_token'].split('.')[0]}"
    shop.call("POST", f"{path}/status", json={"status": "checked_in"})
    shop.call("POST", f"{path}/status", json={"status": "completed"})
    return path


def find(status=200, **params):
    reply = TestClient(app).get("/api/v1/public/search", params=params)
    assert reply.status_code == status, reply.text
    return reply.json()


# Accounts

def test_customer_must_sign_in_to_book_and_sees_own_appointments(shop):
    reply = TestClient(app).post(f"/api/v1/public/salons/{shop.slug}/bookings", json={
        "branch_id": shop.branch["id"], "service_ids": [shop.service["id"]], "local_start": f"{DAY}T10:00",
        "full_name": "Guest", "phone": "03001234567", "email": "g@example.com"})
    assert reply.status_code == 401
    person, other = Person(), Person()
    booking = person.book(shop)
    assert [a["manage_token"] for a in person.call("GET", "/public/my-appointments")] == [booking["manage_token"]]
    assert other.call("GET", "/public/my-appointments") == []
    listed = shop.call("GET", "/customers", params={"search": "Noor"})["items"][0]
    assert (listed["email"], listed["has_account"]) == (person.email, True)
    person.book(shop, "12:00")
    assert shop.call("GET", "/customers", params={"search": "Noor"})["total"] == 1


def test_customer_and_salon_logins_do_not_mix(shop):
    person = Person()
    person.call("GET", "/customers", 401)
    person.call("GET", "/session", 401)
    assert shop.http.get("/api/v1/account").status_code == 401
    cookie = person.http.cookies["salonsphere_customer"]
    assert TestClient(app, cookies={"salonsphere_refresh": cookie}).post("/api/v1/auth/refresh").status_code == 401


def test_session_password_and_profile(shop):
    person = Person()
    person.use(person.call("POST", "/account/refresh")["access_token"])
    person.call("PUT", "/account", 422, json={"full_name": "Noor", "phone": "0300 1234567"})
    assert person.call("PUT", "/account", json={"full_name": "Noor K", "phone": "0092 300 1234567"})["phone"] == "+923001234567"
    person.call("POST", "/account/password", 422, json={"password": "wrong", "new_password": "x" * 12})
    person.call("POST", "/account/password", 204, json={"password": PASSWORD, "new_password": "another-password-2"})
    person.sign_in(401)
    person.sign_in(password="another-password-2")
    person.call("POST", "/account/logout", 204)
    person.call("POST", "/account/refresh", 401)
    Person(person.email, signup=False).call("POST", "/account/signup", 409, json=person.details)


def test_email_must_be_confirmed_when_mail_works(mail):
    person = Person(signup=False)
    assert person.call("POST", "/account/signup", json=person.details) == {"status": "check_email", "access_token": None}
    person.sign_in(403)
    to, _, body = mail()[-1]
    assert to == person.email
    assert person.call("POST", "/links/verify", json={"token": link(body)}) == {"kind": "customer"}
    person.call("POST", "/links/verify", 400, json={"token": link(body)})  # works once
    person.sign_in()
    # Signing up again looks the same from outside, but only the real owner gets an email.
    stranger = Person(person.email, signup=False)
    assert stranger.call("POST", "/account/signup", json=stranger.details)["status"] == "check_email"
    assert "/reset#" in mail()[-1][2]
    person.sign_in()
    with database.SessionLocal() as db:
        assert {m.body for m in db.query(Notification).filter(Notification.kind == "account")} == {""}


def test_customer_password_recovery(mail):
    person = Person(signup=False)
    person.call("POST", "/account/signup", json=person.details)
    person.call("POST", "/account/forgot", 204, json={"email": "nobody@example.com"})
    person.call("POST", "/account/forgot", 204, json={"email": person.email})
    first = link(mail()[-1][2])
    person.call("POST", "/account/forgot", 204, json={"email": person.email})
    second = link(mail()[-1][2])
    new = {"password": "recovered-password-3"}
    person.call("POST", "/links/reset", 400, json={"token": first, **new})  # replaced by the second
    person.call("POST", "/links/verify", 400, json={"token": second})
    person.call("POST", "/links/reset", json={"token": second, **new})
    person.sign_in(401)
    person.sign_in(password=new["password"])
    assert not any(to == "nobody@example.com" for to, _, _ in mail())
    person.call("POST", "/account/forgot", 204, json={"email": person.email})
    third = link(mail()[-1][2])
    with database.SessionLocal() as db:
        db.query(EmailToken).update({"expires_at": utc_now() - timedelta(seconds=1)})
        db.commit()
    person.call("POST", "/links/reset", 400, json={"token": third, **new})


def test_owner_signup_and_recovery(mail):
    http, slug = TestClient(app), f"new-{next(_count)}"
    reply = http.post("/api/v1/tenants", json={
        "name": "Tokyo Hair", "slug": slug, "country_code": "JP", "currency_code": "JPY", "timezone_id": "Asia/Tokyo",
        "owner_email": "boss@example.com", "owner_name": "Boss", "owner_password": PASSWORD})
    assert reply.json()["check_email"] is True
    login = {"tenant_slug": slug, "email": "boss@example.com", "password": PASSWORD}
    assert http.post("/api/v1/auth/login", json=login).status_code == 403
    assert http.post("/api/v1/links/verify", json={"token": link(mail()[-1][2])}).json() == {"kind": "salon"}
    assert http.post("/api/v1/auth/login", json=login).status_code == 200
    who = {"tenant_slug": slug, "email": "boss@example.com"}
    assert http.post("/api/v1/auth/forgot", json={**who, "tenant_slug": "other"}).status_code == 204
    before = len(mail())
    assert http.post("/api/v1/auth/forgot", json=who).status_code == 204
    assert len(mail()) == before + 1
    token = link(mail()[-1][2])
    assert http.post("/api/v1/links/reset", json={"token": token, "password": "short"}).status_code == 422
    assert http.post("/api/v1/links/reset", json={"token": token, "password": "owner-password-22"}).status_code == 200
    assert http.post("/api/v1/auth/refresh").status_code == 401
    assert http.post("/api/v1/auth/login", json={**login, "password": "owner-password-22"}).status_code == 200


def test_known_customer_is_linked_only_after_the_email_is_confirmed(shop):
    email = f"known{next(_count)}@example.com"
    known = shop.call("POST", "/customers", 201, json={"full_name": "Ayesha Private", "email": email, "phone": "03009990001"})
    person = Person(email)
    assert "Ayesha" not in str(person.book(shop))
    assert shop.call("GET", "/customers", params={"search": email})["total"] == 2  # not confirmed: kept apart
    other = Salon(f"other-{next(_count)}")
    other.slug = other.login["tenant_slug"]
    other.call("PUT", "/settings", json=SETTINGS)
    row = other.call("POST", "/customers", 201, json={"full_name": "Ayesha", "email": email, "phone": "03009990002"})
    with database.SessionLocal() as db:
        db.query(CustomerAccount).filter(CustomerAccount.email == email).update({"email_verified_at": utc_now()})
        db.commit()
    person.book(other)
    with database.SessionLocal() as db:
        assert db.get(Customer, UUID(row["id"])).account_id and not db.get(Customer, UUID(known["id"])).account_id


def test_deleting_an_account_keeps_the_salons_records(shop):
    person = Person()
    person.book(shop)
    person.call("PUT", f"/account/favorites/{shop.slug}", 204)
    person.call("POST", "/account/delete", 422, json={"password": "wrong"})
    person.call("POST", "/account/delete", 204, json={"password": PASSWORD})
    person.call("GET", "/account", 401)
    person.sign_in(401)
    assert shop.call("GET", "/customers", params={"search": "Noor"})["total"] == 1


def test_favorites(shop):
    person = Person()
    for _ in range(2):
        person.call("PUT", f"/account/favorites/{shop.slug}", 204)
    assert person.call("GET", "/account")["favorites"] == [shop.slug]
    person.call("DELETE", f"/account/favorites/{shop.slug}", 204)
    assert person.call("GET", "/account")["favorites"] == []


def test_general_rate_limit(monkeypatch):
    monkeypatch.setattr(call_limit, "count", 5)
    call_limit.calls.clear()
    codes = [TestClient(app).get("/health").status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    assert Limit(1, 1).count == 1


# Search and profiles

def test_search_by_place_service_price_and_time(shop):
    city = f"City{next(_count)}"
    assert find(city=city)["total"] == 0
    edit_branch(shop, city=city, latitude="24.8607", longitude="67.0011")
    found = find(latitude=24.87, longitude=67.0, radius_km=2, city=city)["items"][0]
    assert found["slug"] == shop.slug and 0.9 < found["distance_km"] < 1.2
    assert find(latitude=24.95, longitude=67.0, radius_km=5, city=city)["total"] == 0
    assert find(city=city, service="hair")["total"] == 1 and find(city=city, service="massage")["total"] == 0
    assert find(city=city, max_price="1000")["total"] == 0 and find(city=city, max_price="1500.50")["total"] == 1
    assert find(city=city, country="GB")["total"] == 0 and find(city=city, name=shop.slug)["total"] == 1
    assert find(city=city, day=DAY, from_time="16:00", to_time="17:00")["items"][0]["slots"] == ["16:00", "16:15"]
    assert find(city=city, day=DAY, from_time="18:00")["total"] == 0
    assert find(city="%")["total"] == 0
    find(422, latitude=95, longitude=1)
    shop.call("PUT", "/settings", json={**SETTINGS, "listed": False})
    assert find(city=city)["total"] == 0


def test_search_across_the_date_line_and_poles_does_not_fail(shop):
    edit_branch(shop, latitude="-17.0", longitude="179.99")
    assert shop.slug in [i["slug"] for i in find(latitude=-17.0, longitude=-179.99, radius_km=10)["items"]]
    find(latitude=89.99, longitude=0, radius_km=500)


def test_salon_page_and_pictures(shop):
    shop.call("PUT", "/profile", 422, json={"name": "Rose", "website": "javascript:alert(1)"})
    shop.call("PUT", "/profile", json={"name": "Rose", "about": "Family salon", "website": "rose.example.com"})
    raw = io.BytesIO()
    picture = Image.new("RGB", (3000, 1000), "red")
    exif = picture.getexif()
    exif[0x010E] = "secret location"
    picture.save(raw, "JPEG", exif=exif)
    raw = raw.getvalue()

    def upload(data, kind="gallery", status=201):
        return shop.call("POST", "/profile/photos", status, files={"file": ("x.jpg", data)}, data={"kind": kind})
    upload(raw, "logo")
    photos = upload(raw, "logo")["photos"]
    assert [p["kind"] for p in photos] == ["logo"]
    reply = TestClient(app).get(f"/api/v1/public/photos/{photos[0]['id']}")
    with Image.open(io.BytesIO(reply.content)) as saved:
        assert saved.size == (400, 133) and b"secret" not in reply.content
    for bad in (b"<svg onload=alert(1)>", b"", raw[:200]):
        upload(bad, status=422)
    for _ in range(12):
        upload(raw)
    upload(raw, status=409)
    page = TestClient(app).get(f"/api/v1/public/salons/{shop.slug}/page").json()
    assert (page["name"], page["website"], len(page["gallery"])) == ("Rose", "https://rose.example.com", 12)
    other = Salon(f"other-{next(_count)}")
    other.call("DELETE", f"/profile/photos/{photos[0]['id']}", 404)


def test_address_search_is_remembered(monkeypatch):
    calls = []

    class Reply:
        def raise_for_status(self): ...
        def json(self): return [{"display_name": "Karachi", "lat": "24.86", "lon": "67.0"}]
    monkeypatch.setattr(marketplace.httpx, "get", lambda *a, **k: calls.append(k["headers"]["User-Agent"]) or Reply())
    for text in ("Karachi  Clifton", "karachi clifton"):
        assert TestClient(app).get("/api/v1/public/geocode", params={"q": text}).json()[0]["latitude"] == 24.86
    assert len(calls) == 1 and calls[0].startswith("SalonSphere/")


# Holidays, leave, attendance

def test_holidays_and_special_hours(shop):
    person = Person()
    booking = person.book(shop)
    path = f"/branches/{shop.branch['id']}/special-days"
    assert shop.call("POST", path, 201, json={"day": DAY, "note": "Eid"}) == {"affected": 1}
    shop.call("POST", path, 409, json={"day": DAY})
    assert shop.slots() == []
    person.book(shop, "12:00", 409)
    plan_ = shop.call("GET", "/day-plan", params={"branch_id": shop.branch["id"], "day": DAY})
    assert plan_["branch"] is None and plan_["note"] == "Eid"
    shop.call("DELETE", f"/special-days/{shop.call('GET', path)[0]['id']}", 204)
    assert shop.call("POST", path, 201, json={"day": DAY, "opens": "10:30", "closes": "13:00"}) == {"affected": 1}
    assert (shop.slots()[0], shop.slots()[-1]) == ("11:00", "12:15")  # 10:00 booking blocks until 11:00
    assert booking["status"] == "booked"
    shop.call("POST", path, 422, json={"day": "2027-08-01", "opens": "12:00"})
    Salon(f"other-{next(_count)}").call("POST", path, 404, json={"day": "2027-08-01"})


def test_leave_blocks_booking(shop):
    shop.book()
    leave = {"staff_id": shop.staff["id"], "starts_on": DAY, "ends_on": DAY, "kind": "annual"}
    assert shop.call("POST", "/leave", 201, json=leave) == {"affected": 1}
    shop.call("POST", "/leave", 409, json=leave)
    assert shop.slots() == []
    shop.call("DELETE", f"/leave/{shop.call('GET', '/leave')[0]['id']}", 204)
    assert shop.slots()


def test_attendance(shop):
    who, today = {"staff_id": shop.staff["id"]}, TODAY.date().isoformat()
    _, desk, _ = member(shop, "staff")
    row = desk.post("/api/v1/attendance/clock", json=who).json()
    assert row["local_out"] is None
    assert desk.post("/api/v1/attendance/clock", json=who).json()["local_out"]
    fix = {"local_in": f"{(TODAY.date() - timedelta(days=1)).isoformat()}T09:00", "local_out": f"{(TODAY.date() - timedelta(days=1)).isoformat()}T17:30"}
    assert desk.put(f"/api/v1/attendance/{row['id']}", json=fix).status_code == 403
    assert shop.call("PUT", f"/attendance/{row['id']}", json=fix)["minutes"] == 510
    shop.call("PUT", f"/attendance/{row['id']}", 422, json={**fix, "local_out": fix["local_in"]})
    params = {"branch_id": shop.branch["id"], "start": today, "end": today}
    assert shop.call("GET", "/attendance", params=params) == []


# Branch prices and commissions

def test_branch_prices_and_services(shop):
    keep = {k: v for k, v in shop.branch.items() if k != "id"}
    second = shop.call("POST", "/branches", 201, json={**keep, "name": "Clifton"})
    terms = [{"branch_id": shop.branch["id"], "price": "2000"}, {"branch_id": second["id"], "offered": False}]
    shop.call("PUT", f"/services/{shop.service['id']}", json=shop.service_data("Haircut", branches=terms))
    page = TestClient(app).get(f"/api/v1/public/salons/{shop.slug}").json()
    assert {k: D(v) for k, v in page["services"][0]["prices"].items()} == {shop.branch["id"]: 2000}
    assert D(shop.book()["total_price"]) == 2000 and D(sell(shop)["due"]) == 2000
    there = shop.call("POST", "/staff", 201, json={**shop.staff_data, "branch_id": second["id"]})
    shop.call("POST", "/appointments", 422, json=shop.booking("12:00", branch_id=second["id"], staff_id=there["id"]))
    shop.call("PUT", f"/services/{shop.service['id']}", json=shop.service_data("Haircut"))  # left as it was
    assert len(shop.call("GET", "/services")[0]["branch_terms"]) == 2
    other = Salon(f"other-{next(_count)}")
    other.call("PUT", f"/services/{other.service['id']}", 404, json=other.service_data("Haircut", branches=terms))


def test_commission_is_fixed_when_sold(shop):
    shop.call("PUT", f"/staff/{shop.staff['id']}", json={**shop.staff_data, "service_commission": "10", "product_commission": "5"})
    row, by = product(shop), {"staff_id": shop.staff["id"]}
    sell(shop, [{"service_id": shop.service["id"], **by}, {"product_id": row["id"], **by}], discount_type="percent", discount_value="50")
    buy(shop, plan(shop, sessions=1))
    sell(shop, [{**prepaid(shop)[0], **by}], customer_id=shop.customer["id"])
    shop.call("PUT", f"/staff/{shop.staff['id']}", json=shop.staff_data)
    today = TODAY.date().isoformat()
    report = shop.call("GET", "/reports/sales", params={"start": today, "end": today})
    # 750.25 at 10%, 400 at 5%, and a prepaid 1500.50 at 10%
    assert next(D(r["commission"]) for r in report["by_staff"] if r["name"] == "Sara") == D("75.03") + 20 + D("150.05")


# Reviews

def test_reviews_after_the_visit(shop):
    person = Person(full_name="Noor Ali")
    booking = person.book(shop)
    path = f"/public/manage/{booking['manage_token']}/review"
    person.call("POST", path, 409, json={"rating": 5})
    complete(shop, booking)
    assert any(m.kind == "review" for m in database.SessionLocal().query(Notification))
    person.call("POST", path, 422, json={"rating": 6})
    person.call("POST", path, json={"rating": 5, "comment": "Great"})
    assert person.call("POST", path, json={"rating": 4, "comment": "Good"})["review_rating"] == 4
    listed = shop.call("GET", "/reviews")
    assert (listed["total"], listed["average"]) == (1, 4.0)
    shop.call("PUT", f"/reviews/{listed['items'][0]['id']}/reply", 204, json={"reply": "Thank you"})
    page = TestClient(app).get(f"/api/v1/public/salons/{shop.slug}/page").json()
    assert page["reviews"][0] | {"day": ""} == {"author": "Noor A.", "rating": 4, "comment": "Good", "reply": "Thank you",
                                               "branch_name": "Main branch", "day": ""}
    assert page["branches"][0]["rating"] == 4.0
    assert find(name=shop.slug, min_rating=4)["total"] == 1 and find(name=shop.slug, min_rating=4.5)["total"] == 0
    other = Salon(f"other-{next(_count)}")
    other.call("PUT", f"/reviews/{listed['items'][0]['id']}/reply", 404, json={"reply": "x"})


def test_customer_ratings_stay_private(shop):
    person = Person()
    path = complete(shop, person.book(shop))
    row = shop.call("PUT", f"{path}/customer-rating", json={"rating": 2, "note": "Very late"})
    assert (row["customer_rating"], row["customer_average"]) == (2, 2.0)
    assert shop.call("GET", "/customers", params={"search": "Noor"})["items"][0]["rating"] == 2.0
    assert "Very late" not in str(person.call("GET", "/public/my-appointments"))
    assert "customer_rating" not in TestClient(app).get(f"/api/v1/public/salons/{shop.slug}/page").text
    shop.call("PUT", f"/appointments/{shop.book('14:00')['id']}/customer-rating", 409, json={"rating": 5})
    Salon(f"other-{next(_count)}").call("PUT", f"{path}/customer-rating", 404, json={"rating": 1})


# Many salons

def test_admin_sees_and_suspends_salons(shop):
    admin = Salon(f"admin-{next(_count)}")
    admin.call("GET", "/platform/salons", 403)
    with database.SessionLocal() as db:
        user = db.query(User).join(Tenant).filter(Tenant.slug == admin.login["tenant_slug"]).one()
        db.add(UserRole(user_id=user.id, role_id=db.query(Role.id).filter(Role.name == "super_admin").scalar()))
        db.commit()
    row = admin.call("GET", "/platform/salons", params={"search": shop.slug})["items"][0]
    assert (row["owner_email"], row["branches"], row["online"]) == ("owner@example.com", 1, True)
    admin.call("POST", f"/platform/salons/{row['id']}/status", 204, json={"status": "suspended"})
    shop.call("GET", "/session", 401)
    assert shop.http.post("/api/v1/auth/refresh").status_code == shop.http.post("/api/v1/auth/login", json=shop.login).status_code == 401
    assert find(name=shop.slug)["total"] == 0
    admin.call("POST", f"/platform/salons/{row['id']}/status", 204, json={"status": "active"})
    shop.call("GET", "/session")
    me = admin.call("GET", "/platform/salons", params={"search": admin.login["tenant_slug"]})["items"][0]
    admin.call("POST", f"/platform/salons/{me['id']}/status", 409, json={"status": "suspended"})
    admin.call("GET", f"/customers/{shop.customer['id']}/appointments", 404)  # still cannot open their data


def test_regions_cover_the_world():
    regions = TestClient(app).get("/api/v1/public/regions").json()
    codes = {c["code"] for c in regions["countries"]}
    assert len(codes) > 230 and {"PK", "IN", "SA", "TR", "FR", "BR"} <= codes and "email" not in str(regions["countries"])
