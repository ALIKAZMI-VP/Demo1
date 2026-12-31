"""Memberships, prepaid packages and loyalty points."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.database as database
from app.main import app
from app.models import CustomerPlan
from app.modules.plans import last_day
from test_online import SETTINGS
from test_phase2 import Salon, _count, on_postgres, salon, tables  # noqa: F401
from test_phase5 import TODAY, member, product, sale, sell


def plan(salon, sessions=0, **extra):
    services = [{"service_id": salon.service["id"], "quantity": sessions}] if sessions else []
    return salon.call("POST", "/plans", 201, json={
        "name": f"Plan {next(_count)}", "price": "5000", "valid_months": 1, "services": services, **extra})


def buy(salon, bought, **extra):
    return sell(salon, [{"plan_id": bought["id"]}], customer_id=salon.customer["id"], **extra)


def benefits(salon):
    return salon.call("GET", f"/customers/{salon.customer['id']}/benefits")


def prepaid(salon, quantity=1):
    return [{"service_id": salon.service["id"], "quantity": quantity, "customer_plan_id": benefits(salon)["plans"][0]["id"]}]


def left(salon):
    return benefits(salon)["plans"][0]["services"][0]["left"]


def loyalty(salon, spend="100", value="2"):
    salon.call("PUT", "/settings", json={**SETTINGS, "loyalty_spend": spend, "point_value": value})


def change_dates(row_id, **values):
    with database.SessionLocal() as db:
        db.query(CustomerPlan).filter(CustomerPlan.id == UUID(row_id)).update(values)
        db.commit()


@pytest.mark.parametrize("start, months, end", [
    ("2027-01-15", 1, "2027-02-14"), ("2027-01-31", 1, "2027-02-28"), ("2028-02-29", 12, "2029-02-28"),
    ("2027-01-01", 12, "2027-12-31"), ("2027-12-01", 1, "2027-12-31"),
])
def test_last_valid_day(start, months, end):
    assert last_day(date.fromisoformat(start), months) == date.fromisoformat(end)


def test_package_is_used_up(salon):
    invoice = buy(salon, plan(salon, sessions=3))
    assert (D(invoice["due"]), left(salon)) == (5000, 3)
    used = sell(salon, prepaid(salon, 2), customer_id=salon.customer["id"])
    assert (D(used["due"]), used["status"], left(salon)) == (0, "paid", 1)
    lines = prepaid(salon) + prepaid(salon)  # two lines cannot share the last one
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, lines, customer_id=salon.customer["id"]))
    today = TODAY.date().isoformat()
    report = salon.call("GET", "/reports/sales", params={"start": today, "end": today})
    assert D(report["net_sales"]) == 5000


def test_plan_needs_customer_full_payment_and_dates(salon):
    bought = plan(salon, sessions=1)
    salon.call("POST", "/invoices/quote", 422, json=sale(salon, [{"plan_id": bought["id"]}]))
    buy(salon, bought, pay="100", status=422)
    buy(salon, bought)
    row = benefits(salon)["plans"][0]
    assert (row["starts_on"], row["status"]) == (TODAY.date().isoformat(), "active")
    buy(salon, bought)  # renewing early starts the day after
    newest = benefits(salon)["plans"][0]
    assert (newest["starts_on"], newest["status"]) == ((date.fromisoformat(row["ends_on"]) + timedelta(days=1)).isoformat(), "upcoming")
    lines = [{"service_id": salon.service["id"], "customer_plan_id": newest["id"]}]
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, lines, customer_id=salon.customer["id"]))
    change_dates(row["id"], starts_on=TODAY.date() - timedelta(days=9), ends_on=TODAY.date() - timedelta(days=1))
    lines[0]["customer_plan_id"] = row["id"]
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, lines, customer_id=salon.customer["id"]))
    assert [salon.call("GET", "/customer-plans", params={"show": show})["total"] for show in ("active", "ended")] == [1, 1]


def test_membership_discount_comes_before_other_discounts(salon):
    row = product(salon)
    buy(salon, plan(salon, service_discount="20", product_discount="10"))
    lines = [{"service_id": salon.service["id"]}, {"product_id": row["id"]}]
    quote = salon.call("POST", "/invoices/quote", json=sale(salon, lines, customer_id=salon.customer["id"],
                                                          discount_type="percent", discount_value="50"))
    # 1500.50 less 20% and 800 less 10% is 1920.40; half of that is left
    assert (D(quote["member_discount"]), D(quote["discount"]), D(quote["due"])) == (D("380.10"), D("1340.30"), D("960.20"))
    assert D(salon.call("POST", "/invoices/quote", json=sale(salon, lines))["due"]) == D("2300.50")  # someone else
    _, staff, _ = member(salon, "staff")  # staff cannot give discounts, but members still get theirs
    reply = staff.post("/api/v1/invoices/quote", json=sale(salon, lines, customer_id=salon.customer["id"]))
    assert D(reply.json()["due"]) == D("1920.40")


def test_sold_plans_keep_their_terms(salon):
    bought = plan(salon, sessions=2)
    buy(salon, bought)
    salon.call("PUT", f"/plans/{bought['id']}", json={"name": "Changed", "price": "1", "valid_months": 1, "service_discount": "5"})
    assert left(salon) == 2 and benefits(salon)["plans"][0]["name"] == bought["name"]


def test_voids_return_sessions_and_protect_used_plans(salon):
    sold = buy(salon, plan(salon, sessions=2))
    used = sell(salon, prepaid(salon), customer_id=salon.customer["id"])
    refund = {"method": "cash", "amount": "5000", "reason": "Changed mind", "idempotency_key": str(uuid4())}
    salon.call("POST", f"/invoices/{sold['id']}/refunds", json=refund)
    salon.call("POST", f"/invoices/{sold['id']}/void", 409, json={"reason": "Mistake"})
    salon.call("POST", f"/invoices/{used['id']}/void", json={"reason": "Mistake"})
    assert left(salon) == 2
    salon.call("POST", f"/invoices/{sold['id']}/void", json={"reason": "Mistake"})
    assert benefits(salon)["plans"][0]["status"] == "cancelled"


def test_prepaid_service_pays_for_an_appointment(salon):
    buy(salon, plan(salon, sessions=1))
    booking = salon.book()
    salon.call("POST", f"/appointments/{booking['id']}/status", json={"status": "checked_in"})
    invoice = sell(salon, prepaid(salon), customer_id=salon.customer["id"], appointment_id=booking["id"])
    assert D(invoice["due"]) == 0 and left(salon) == 0


def test_points_are_earned_used_and_returned(salon):
    loyalty(salon)
    who = {"customer_id": salon.customer["id"]}
    first = sell(salon, **who)  # 1500.50 earns 15
    assert first["points_earned"] == benefits(salon)["points"] == 15
    second = sell(salon, points=10, **who)  # 10 points are worth 20
    assert (D(second["due"]), second["points_used"], benefits(salon)["points"]) == (D("1480.50"), 10, 19)
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, points=20, **who))
    salon.call("POST", "/invoices/quote", 422, json=sale(salon, points=1))
    refund = {"method": "cash", "amount": "1000", "reason": "Unhappy", "idempotency_key": str(uuid4())}
    path = f"/invoices/{second['id']}"
    assert salon.call("POST", f"{path}/refunds", json=refund)["points_earned"] == 4  # 480.50 kept
    assert benefits(salon)["points"] == 9
    salon.call("POST", f"{path}/refunds", json={**refund, "amount": "480.50", "idempotency_key": str(uuid4())})
    salon.call("POST", f"{path}/void", json={"reason": "Mistake"})
    assert benefits(salon)["points"] == 15
    assert sum(entry["change"] for entry in benefits(salon)["history"]) == 15


def test_points_wait_for_full_payment(salon):
    loyalty(salon)
    invoice = sell(salon, pay="500", customer_id=salon.customer["id"])
    assert benefits(salon)["points"] == 0
    salon.call("POST", f"/invoices/{invoice['id']}/payments",
               json={"method": "cash", "amount": "1000.50", "idempotency_key": str(uuid4())})
    assert benefits(salon)["points"] == 15


def test_refund_after_points_are_spent_does_not_go_below_zero(salon):
    loyalty(salon)
    invoice = sell(salon, customer_id=salon.customer["id"])
    salon.call("POST", f"/customers/{salon.customer['id']}/points", 204, json={"change": -12, "reason": "Gift given"})
    salon.call("POST", f"/customers/{salon.customer['id']}/points", 422, json={"change": -4, "reason": "Too many"})
    salon.call("POST", f"/invoices/{invoice['id']}/refunds",
               json={"method": "cash", "amount": "1500.50", "reason": "Unhappy", "idempotency_key": str(uuid4())})
    assert benefits(salon)["points"] == 0


def test_points_cannot_exceed_the_sale(salon):
    loyalty(salon, value="1000")
    sell(salon, customer_id=salon.customer["id"])
    salon.call("POST", "/invoices/quote", 422, json=sale(salon, points=2, customer_id=salon.customer["id"]))


def test_plans_and_points_stay_inside_one_salon(salon):
    other, bought = Salon(f"other-{next(_count)}"), plan(salon, sessions=1)
    buy(salon, bought)
    mine = benefits(salon)["plans"][0]
    assert other.call("GET", "/plans") == [] and other.call("GET", "/customer-plans")["total"] == 0
    other.call("GET", f"/customers/{salon.customer['id']}/benefits", 404)
    other.call("POST", f"/customers/{salon.customer['id']}/points", 404, json={"change": 5, "reason": "Theft"})
    other.call("POST", f"/customer-plans/{mine['id']}/cancel", 404)
    who = {"customer_id": other.customer["id"]}
    other.call("POST", "/invoices/quote", 404, json=sale(other, [{"plan_id": bought["id"]}], **who))
    lines = [{"service_id": other.service["id"], "customer_plan_id": mine["id"]}]
    other.call("POST", "/invoices/quote", 409, json=sale(other, lines, **who))
    other.call("POST", "/plans", 404, json={"name": "Copy", "price": "1", "valid_months": 1,
                                           "services": [{"service_id": salon.service["id"], "quantity": 1}]})


def test_who_may_change_plans(salon):
    buy(salon, plan(salon, sessions=1))
    row, (_, staff, _) = benefits(salon)["plans"][0], member(salon, "staff")
    assert staff.post(f"/api/v1/customer-plans/{row['id']}/cancel").status_code == 403
    assert staff.post(f"/api/v1/customers/{salon.customer['id']}/points", json={"change": 5, "reason": "Friend"}).status_code == 403
    assert staff.post("/api/v1/plans", json={"name": "Free", "price": "0", "valid_months": 1, "service_discount": "100"}).status_code == 403
    salon.call("POST", f"/customer-plans/{row['id']}/cancel", 204)
    salon.call("POST", f"/customer-plans/{row['id']}/cancel", 409)
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, prepaid(salon), customer_id=salon.customer["id"]))
    salon.call("POST", "/plans", 422, json={"name": "Empty", "price": "1", "valid_months": 1})


@on_postgres
def test_last_session_and_points_cannot_be_used_twice_at_once(salon):
    loyalty(salon)
    buy(salon, plan(salon, sessions=1))  # also earns 50 points
    lines, who = prepaid(salon), {"customer_id": salon.customer["id"]}

    def attempt(body):
        payload = {**body, "idempotency_key": str(uuid4())}
        return TestClient(app, headers=dict(salon.http.headers)).post("/api/v1/invoices", json=payload).status_code

    session = {**sale(salon, lines, **who), "expected_due": "0", "payments": []}
    points = {**sale(salon, points=50, **who), "expected_due": "1400.50", "payments": []}
    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(attempt, [session] * 4)) == [201, 409, 409, 409]
        assert sorted(pool.map(attempt, [points] * 4)) == [201, 409, 409, 409]
    assert left(salon) == benefits(salon)["points"] == 0
