from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import app.database as database
from app.database import Base
from app.main import app
from app.models import Appointment, AuditLog, RefreshToken, Role, Staff, Tenant, User, UserRole
from app.modules.booking import local_to_utc
from app.seed import seed_global_data

ALL_WEEK = [{"weekday": day, "opens": "09:00", "closes": "17:00"} for day in range(7)]
DAY = (date.today() + timedelta(days=30)).isoformat()
on_postgres = pytest.mark.skipif(database.engine.dialect.name != "postgresql", reason="needs TEST_DATABASE_URL")


class Salon:
    """A signed-in salon with one service, one staff member and one customer."""

    def __init__(self, slug, country="PK", currency="PKR", zone="Asia/Karachi"):
        self.http = TestClient(app)
        self.login = {"tenant_slug": slug, "email": "owner@example.com", "password": "a-secure-password"}
        response = self.http.post("/api/v1/tenants", json={
            "name": slug, "slug": slug, "country_code": country, "currency_code": currency, "timezone_id": zone,
            "owner_email": "owner@example.com", "owner_name": "Owner", "owner_password": "a-secure-password",
        })
        assert response.status_code == 201, response.text
        token = self.http.post("/api/v1/auth/login", json=self.login).json()["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"
        self.branch = self.call("GET", "/branches")[0]
        self.service = self.call("POST", "/services", 201, json=self.service_data("Haircut"))
        self.staff_data = {"full_name": "Sara", "branch_id": self.branch["id"],
                           "service_ids": [self.service["id"]], "hours": ALL_WEEK}
        self.staff = self.call("POST", "/staff", 201, json=self.staff_data)
        self.customer = self.call("POST", "/customers", 201, json={"full_name": "Ayesha"})

    def service_data(self, name, **extra):
        return {"name": name, "duration_minutes": 45, "buffer_minutes": 15, "price": "1500.50", **extra}

    def call(self, method, path, status=200, **kwargs):
        response = self.http.request(method, f"/api/v1{path}", **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def booking(self, at="10:00", day=DAY, **extra):
        return {"branch_id": self.branch["id"], "staff_id": self.staff["id"], "customer_id": self.customer["id"],
                "service_ids": [self.service["id"]], "local_start": f"{day}T{at}", **extra}

    def book(self, at="10:00", status=201, **extra):
        return self.call("POST", "/appointments", status, json=self.booking(at, **extra))

    def slots(self, **extra):
        return self.call("GET", "/appointments/slots", params={
            "branch_id": self.branch["id"], "staff_id": self.staff["id"], "day": DAY,
            "service_ids": [self.service["id"]], **extra})


@pytest.fixture(scope="module", autouse=True)
def tables():
    Base.metadata.drop_all(database.engine)
    Base.metadata.create_all(database.engine)
    with database.SessionLocal() as db:
        seed_global_data(db)
        db.commit()


_count = iter(range(1000))


@pytest.fixture
def salon():
    return Salon(f"salon-{next(_count)}")


def test_booking_blocks_its_time_and_buffer(salon):
    assert salon.slots()[0] == "09:00" and salon.slots()[-1] == "16:15"
    created = salon.book("10:00")
    assert (created["local_start"], created["local_end"]) == (f"{DAY}T10:00", f"{DAY}T10:45")
    assert float(created["total_price"]) == 1500.5 and created["currency_code"] == "PKR"
    assert created["starts_at"].startswith(f"{DAY}T05:00")  # Karachi is UTC+5
    free = salon.slots()
    assert "09:00" in free and "11:00" in free
    assert not {"09:15", "10:00", "10:45"} & set(free)
    assert "taken" in salon.book("10:45", 409)["detail"]
    salon.book("11:00")


def test_cancelling_frees_the_slot_and_finished_bookings_are_final(salon):
    row = salon.book()
    path = f"/appointments/{row['id']}"
    salon.call("POST", f"{path}/status", 409, json={"status": "no_show"})  # not started yet
    salon.call("POST", f"{path}/status", json={"status": "cancelled"})
    salon.call("POST", f"{path}/status", 409, json={"status": "confirmed"})
    salon.call("POST", f"{path}/reschedule", 409,
               json={"staff_id": salon.staff["id"], "local_start": f"{DAY}T12:00"})
    salon.book()


def test_status_flow_and_reschedule(salon):
    row, other = salon.book("10:00"), salon.book("14:00")
    path = f"/appointments/{row['id']}"
    assert "10:15" in salon.slots(appointment_id=row["id"])  # may overlap its own old time
    move = {"staff_id": salon.staff["id"], "local_start": f"{DAY}T10:15"}
    assert salon.call("POST", f"{path}/reschedule", json=move)["local_start"] == f"{DAY}T10:15"
    salon.call("POST", f"{path}/reschedule", 409, json={**move, "local_start": other["local_start"]})
    for status in ("confirmed", "checked_in", "completed"):
        assert salon.call("POST", f"{path}/status", json={"status": status})["status"] == status


@pytest.mark.parametrize("change", [
    {"local_start": f"{DAY}T08:30"}, {"local_start": f"{DAY}T16:30"}, {"local_start": "2020-01-01T10:00"},
    {"local_start": f"{DAY}T10:00Z"}, {"service_ids": []},
])
def test_impossible_bookings_are_rejected(salon, change):
    salon.call("POST", "/appointments", 422, json=salon.booking() | change)


def test_staff_must_offer_the_service_and_be_working(salon):
    other = salon.call("POST", "/services", 201, json=salon.service_data("Facial"))
    salon.book(status=422, service_ids=[other["id"]])
    salon.call("PUT", f"/staff/{salon.staff['id']}", json={**salon.staff_data, "hours": []})
    assert salon.slots() == []
    salon.book(status=422)


def test_old_bookings_keep_their_price(salon):
    row = salon.book()
    salon.call("PUT", f"/services/{salon.service['id']}", json=salon.service_data("Haircut", price="9999"))
    listed = salon.call("GET", "/appointments", params={"branch_id": salon.branch["id"], "day": DAY})
    assert listed[0]["id"] == row["id"] and float(listed[0]["total_price"]) == 1500.5


def test_staff_with_upcoming_bookings_cannot_be_deactivated(salon):
    salon.book()
    salon.call("PUT", f"/staff/{salon.staff['id']}", 409, json={**salon.staff_data, "active": False})


def test_phone_numbers_become_international_and_unique(salon):
    first = salon.call("POST", "/customers", 201, json={"full_name": "Bilal", "phone": "0300 123-4567"})
    assert first["phone"] == "+923001234567"
    salon.call("POST", "/customers", 409, json={"full_name": "Copy", "phone": "+92 300 1234567"})
    salon.call("POST", "/customers", 422, json={"full_name": "Bad", "phone": "12"})
    found = salon.call("GET", "/customers", params={"search": "0300123"})
    assert [c["full_name"] for c in found["items"]] == ["Bilal"]
    assert salon.call("GET", "/customers", params={"search": "%"})["total"] == 0


def test_price_precision_follows_the_currency(salon):
    salon.call("POST", "/services", 422, json=salon.service_data("Wax", price="10.005"))
    salon.call("POST", "/services", 409, json=salon.service_data("Haircut"))


def test_salons_cannot_see_or_use_each_others_data(salon):
    row, other = salon.book(), Salon(f"other-{next(_count)}")
    assert other.call("GET", "/customers")["total"] == 1
    assert len(other.call("GET", "/services")) == len(other.call("GET", "/staff")) == 1
    other.call("GET", "/appointments", 404, params={"branch_id": salon.branch["id"], "day": DAY})
    other.call("GET", "/dashboard", 404, params={"branch_id": salon.branch["id"]})
    other.call("GET", f"/customers/{salon.customer['id']}/appointments", 404)
    other.call("POST", f"/appointments/{row['id']}/status", 404, json={"status": "cancelled"})
    other.call("PUT", f"/services/{salon.service['id']}", 404, json=salon.service_data("Stolen"))
    other.call("PUT", f"/customers/{salon.customer['id']}", 404, json={"full_name": "Stolen"})
    for field in ("branch_id", "staff_id", "customer_id"):
        other.book(status=404, **{field: getattr(salon, field.removesuffix("_id"))["id"]})
    other.book(status=404, service_ids=[salon.service["id"]])
    other.call("POST", "/staff", 404, json={**other.staff_data, "branch_id": salon.branch["id"]})
    other.call("POST", "/staff", 404, json={**other.staff_data, "service_ids": [salon.service["id"]]})


def test_everything_needs_a_login():
    http = TestClient(app)
    for path in ("branches", "services", "staff", "customers", "session"):
        assert http.get(f"/api/v1/{path}").status_code == 401


def test_changes_are_audited_without_private_notes(salon):
    salon.call("PUT", f"/customers/{salon.customer['id']}", json={"full_name": "Ayesha K", "notes": "secret allergy"})
    with database.SessionLocal() as db:
        rows = db.query(AuditLog).filter(AuditLog.entity_id == salon.customer["id"]).order_by(AuditLog.timestamp).all()
    assert [row.action for row in rows] == ["create", "update"]
    assert "Ayesha K" in rows[1].new_values and "secret" not in rows[1].new_values


def test_session_survives_refresh_and_ends_on_logout(salon):
    session = salon.call("GET", "/session")
    assert session["currency_code"] == "PKR" and "appointments.manage" in session["permissions"]
    old = salon.http.cookies["salonsphere_refresh"]
    assert salon.call("POST", "/auth/refresh")["access_token"]
    assert salon.http.cookies["salonsphere_refresh"] != old
    salon.call("POST", "/auth/logout", 204)
    salon.http.cookies.clear()
    salon.http.cookies.set("salonsphere_refresh", old)
    salon.call("POST", "/auth/refresh", 401)


def test_reused_refresh_token_ends_the_session(salon):
    old = salon.http.cookies["salonsphere_refresh"]
    salon.call("POST", "/auth/refresh")
    new = salon.http.cookies["salonsphere_refresh"]
    with database.SessionLocal() as db:
        db.query(RefreshToken).filter(RefreshToken.rotated_at.is_not(None)).update(
            {"rotated_at": datetime.now(UTC) - timedelta(minutes=5)})
        db.commit()
    for token in (old, new):
        http = TestClient(app, cookies={"salonsphere_refresh": token})
        assert http.post("/api/v1/auth/refresh").status_code == 401


def test_clock_changes():
    london = ZoneInfo("Europe/London")
    assert local_to_utc(datetime(2027, 7, 1, 10), london).hour == 9
    assert local_to_utc(datetime(2027, 1, 1, 10), london).hour == 10
    for skipped_or_repeated in (datetime(2027, 3, 28, 1, 30), datetime(2027, 10, 31, 1, 30)):
        with pytest.raises(ValueError):
            local_to_utc(skipped_or_repeated, london)


@on_postgres
def test_simultaneous_bookings_only_one_wins(salon):
    def attempt(_):
        http = TestClient(app, headers=dict(salon.http.headers))
        return http.post("/api/v1/appointments", json=salon.booking()).status_code

    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(attempt, range(12)))
    assert sorted(results) == [201] + [409] * 11


@on_postgres
def test_database_itself_rejects_overlaps_and_cross_salon_links(salon):
    row, other = salon.book(), Salon(f"other-{next(_count)}")
    with database.SessionLocal() as db:
        saved = db.query(Appointment).filter(Appointment.id == row["id"]).one()
        copied = {c.key: getattr(saved, c.key) for c in Appointment.__table__.columns if c.key != "id"}
        for change in ({}, {"staff_id": db.query(Staff.id).filter(Staff.id == other.staff["id"]).scalar()}):
            with pytest.raises(IntegrityError):
                db.add(Appointment(**copied | change))
                db.flush()
            db.rollback()


def test_staff_role_can_book_but_not_change_the_catalogue(salon):
    with database.SessionLocal() as db:
        user = db.query(User).join(Tenant).filter(Tenant.slug == salon.login["tenant_slug"]).one()
        link = db.query(UserRole).filter(UserRole.user_id == user.id).one()
        link.role_id = db.query(Role.id).filter(Role.name == "staff").scalar()
        db.commit()
    salon.book()
    salon.call("POST", "/services", 403, json=salon.service_data("Facial"))
    salon.call("PUT", f"/staff/{salon.staff['id']}", 403, json=salon.staff_data)
