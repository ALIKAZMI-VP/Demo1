"""Team logins, taxes, products, sales, cash closing and reports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Service, TaxRate
from app.modules import sessions
from app.modules.billing import Item, calculate
from test_phase2 import Salon, _count, on_postgres, salon, tables  # noqa: F401

PASSWORD = "team-password-123"
TODAY = datetime.now(UTC) + timedelta(hours=5)  # Karachi


def product(salon, stock=10, **extra):
    row = salon.call("POST", "/products", 201, json={"name": f"Shampoo {next(_count)}", "price": "800", **extra})
    if stock:
        change_stock(salon, row, stock)
    return row


def change_stock(salon, row, change, reason="received", status=200):
    return salon.call("POST", f"/products/{row['id']}/stock", status,
                      json={"branch_id": salon.branch["id"], "change": change, "reason": reason})


def stock(salon, row):
    return next(p for p in salon.call("GET", "/products") if p["id"] == row["id"])["stock"][0]["quantity"]


def sale(salon, lines=None, **extra):
    return {"branch_id": salon.branch["id"], "lines": lines or [{"service_id": salon.service["id"]}], **extra}


def sell(salon, lines=None, pay="all", status=201, method="cash", key=None, **extra):
    body = sale(salon, lines, **extra)
    due = salon.call("POST", "/invoices/quote", json=body)["due"]
    amount = due if pay == "all" else pay
    payments = [{"method": method, "amount": amount}] if D(amount) else []
    return salon.call("POST", "/invoices", status, json={
        **body, "expected_due": due, "payments": payments, "idempotency_key": key or str(uuid4())})


def member(salon, role):
    email = f"{role}{next(_count)}@example.com"
    row = salon.call("POST", "/team", 201, json={"full_name": role, "email": email, "role": role, "password": PASSWORD})
    http = TestClient(app)
    login = {"tenant_slug": salon.login["tenant_slug"], "email": email, "password": PASSWORD}
    token = http.post("/api/v1/auth/login", json=login).json()["access_token"]
    http.headers["Authorization"] = f"Bearer {token}"
    return row, http, login


@pytest.mark.parametrize("percent, inclusive, discount, tax, total", [
    ("16", False, "0", "480.00", "3480.00"), ("16", True, "0", "413.79", "3000.00"),
    ("16", False, "100", "464.00", "3364.00"), ("0", False, "3000", "0.00", "0.00"),
])
def test_tax_and_discount(percent, inclusive, discount, tax, total):
    rate = TaxRate(name="GST", percent=D(percent), inclusive=inclusive, active=True)
    items = [Item(Service(name="A", tax_rate=rate), 3, D(1000))]
    result = calculate(items, D(discount), 2)
    assert (result.tax, result.total) == (D(tax), D(total))


def test_split_discount_adds_up_exactly():
    items = [Item(Service(name="A", tax_rate=None), 1, D("33.33")) for _ in range(3)]
    result = calculate(items, D("10.00"), 2)
    assert sum(i.discount for i in items) == D("10.00") and result.total == D("89.99")


def test_sale_with_tax_products_and_split_payment(salon):
    rate = salon.call("POST", "/tax-rates", 201, json={"name": "GST", "percent": "16"})
    row = product(salon, tax_rate_id=rate["id"])
    lines = [{"service_id": salon.service["id"], "staff_id": salon.staff["id"]}, {"product_id": row["id"], "quantity": 2}]
    invoice = sell(salon, lines, pay="1000", customer_id=salon.customer["id"], tip="100")
    # 1500.50 + 1600 + 256 tax + 100 tip
    assert D(invoice["due"]) == D("3456.50") and D(invoice["balance"]) == D("2456.50")
    assert (invoice["number"], invoice["status"], stock(salon, row)) == (1, "part_paid", 8)
    pay = {"method": "card", "amount": "2456.50", "idempotency_key": str(uuid4())}
    path = f"/invoices/{invoice['id']}/payments"
    salon.call("POST", path, 422, json={**pay, "amount": "2456.51"})
    assert salon.call("POST", path, json=pay)["status"] == "paid"
    assert len(salon.call("POST", path, json=pay)["payments"]) == 2  # sent twice, saved once
    salon.call("PUT", f"/tax-rates/{rate['id']}", json={"name": "GST", "percent": "18"})
    assert D(salon.call("GET", f"/invoices/{invoice['id']}")["tax"]) == 256  # issued invoices do not change


def test_repeating_a_checkout_does_not_sell_twice(salon):
    row, key = product(salon), str(uuid4())
    first, second = (sell(salon, [{"product_id": row["id"]}], key=key) for _ in range(2))
    assert first["id"] == second["id"] and stock(salon, row) == 9
    assert sell(salon)["number"] == 2


def test_cannot_oversell_or_oversettle(salon):
    row = product(salon, stock=1)
    sell(salon, [{"product_id": row["id"], "quantity": 2}], status=409)
    assert stock(salon, row) == 1 and salon.call("GET", "/invoices")["total"] == 0
    sell(salon, pay="1500.51", status=422)
    sell(salon, pay="100", status=422)  # a balance needs a customer
    body = {**sale(salon), "expected_due": "1", "payments": [], "idempotency_key": str(uuid4())}
    salon.call("POST", "/invoices", 409, json=body)
    salon.call("POST", "/invoices/quote", 422, json=sale(salon, discount_value="9999"))
    change_stock(salon, row, -5, "damaged", 409)
    change_stock(salon, row, 5, "damaged", 422)


def test_refund_and_void(salon):
    row = product(salon)
    invoice = sell(salon, [{"product_id": row["id"]}])
    path = f"/invoices/{invoice['id']}"
    refund = {"method": "cash", "amount": "300", "reason": "Damaged box"}
    salon.call("POST", f"{path}/void", 409, json={"reason": "Mistake"})
    assert salon.call("POST", f"{path}/refunds", json={**refund, "idempotency_key": str(uuid4())})["status"] == "part_refunded"
    salon.call("POST", f"{path}/refunds", 422, json={**refund, "amount": "500.01", "idempotency_key": str(uuid4())})
    salon.call("POST", f"{path}/refunds", json={**refund, "amount": "500", "idempotency_key": str(uuid4())})
    assert salon.call("POST", f"{path}/void", json={"reason": "Mistake"})["status"] == "void"
    assert stock(salon, row) == 10
    salon.call("POST", f"{path}/void", 409, json={"reason": "Again"})


def test_appointment_checkout(salon):
    booking = salon.book()
    salon.call("PUT", f"/services/{salon.service['id']}", json=salon.service_data("Haircut", price="9999"))
    link = {"appointment_id": booking["id"], "customer_id": salon.customer["id"]}
    salon.call("POST", "/invoices/quote", 409, json=sale(salon, **link))  # not checked in
    salon.call("POST", f"/appointments/{booking['id']}/status", json={"status": "checked_in"})
    invoice = sell(salon, **link)
    assert D(invoice["due"]) == D("1500.50")  # the booked price, not today's
    listed = salon.call("GET", "/appointments", params={"branch_id": salon.branch["id"], "day": booking["local_start"][:10]})
    assert (listed[0]["status"], listed[0]["invoice_id"]) == ("completed", invoice["id"])
    sell(salon, status=409, **link)


def test_roles(salon):
    _, staff, _ = member(salon, "staff")
    _, manager, _ = member(salon, "manager")
    assert staff.get("/api/v1/customers").status_code == manager.get("/api/v1/reports/sales?start=2027-01-01&end=2027-01-02").status_code == 200
    discounted = sale(salon, discount_type="percent", discount_value="10")
    assert staff.post("/api/v1/invoices/quote", json=sale(salon)).status_code == 200
    assert staff.post("/api/v1/invoices/quote", json=discounted).status_code == 403
    assert manager.post("/api/v1/invoices/quote", json=discounted).status_code == 200
    invoice = sell(salon)
    refund = {"method": "cash", "amount": "1", "reason": "Test", "idempotency_key": str(uuid4())}
    assert staff.post(f"/api/v1/invoices/{invoice['id']}/refunds", json=refund).status_code == 403
    assert staff.get("/api/v1/reports/sales?start=2027-01-01&end=2027-01-02").status_code == 403
    for http in (staff, manager):
        assert http.get("/api/v1/team").status_code == 403


def test_team_logins_can_be_changed_and_stopped(salon):
    row, http, login = member(salon, "staff")
    update = {"full_name": "New Name", "email": row["email"], "role": "manager", "is_active": True}
    assert salon.call("PUT", f"/team/{row['id']}", json=update)["role"] == "manager"
    assert "reports.read" in http.get("/api/v1/session").json()["permissions"]
    salon.call("POST", f"/team/{row['id']}/password", 204, json={"password": "another-password-1"})
    assert http.post("/api/v1/auth/refresh").status_code == 401
    assert http.post("/api/v1/auth/login", json=login).status_code == 401
    assert http.post("/api/v1/auth/login", json={**login, "password": "another-password-1"}).status_code == 200
    salon.call("PUT", f"/team/{row['id']}", json={**update, "is_active": False})
    assert http.get("/api/v1/session").status_code == 401
    owner = next(m for m in salon.call("GET", "/team") if m["role"] == "tenant_owner")
    salon.call("PUT", f"/team/{owner['id']}", 403, json=update)
    salon.call("POST", "/team", 409, json={"full_name": "Copy", "email": login["email"], "role": "staff", "password": PASSWORD})
    salon.call("POST", "/team", 422, json={"full_name": "Boss", "email": "b@example.com", "role": "super_admin", "password": PASSWORD})


def test_changing_your_password_signs_out_other_devices(salon):
    other = TestClient(app)
    other.post("/api/v1/auth/login", json=salon.login)
    salon.call("POST", "/auth/password", 422, json={"current_password": "wrong", "new_password": PASSWORD})
    salon.call("POST", "/auth/password", 204, json={"current_password": salon.login["password"], "new_password": PASSWORD})
    assert other.post("/api/v1/auth/refresh").status_code == 401
    salon.call("POST", "/auth/refresh")


def test_too_many_failed_logins_are_blocked(salon):
    http = TestClient(app)
    for _ in range(sessions.MAX_FAILED_LOGINS):
        assert http.post("/api/v1/auth/login", json={**salon.login, "password": "wrong"}).status_code == 401
    assert http.post("/api/v1/auth/login", json=salon.login).status_code == 429


def test_closing_and_report_agree(salon):
    today = TODAY.date().isoformat()
    invoice = sell(salon, [{"service_id": salon.service["id"], "staff_id": salon.staff["id"]}], tip="50",
                   tip_staff_id=salon.staff["id"], discount_value="0.50")
    sell(salon, method="card")
    salon.call("POST", f"/invoices/{invoice['id']}/refunds",
               json={"method": "cash", "amount": "200", "reason": "Unhappy", "idempotency_key": str(uuid4())})
    count = {"branch_id": salon.branch["id"], "day": today, "opening_cash": "1000", "counted_cash": "2350"}
    closing = salon.call("POST", "/closings", json=count)
    assert D(closing["cash_movement"]) == 1350 and D(closing["saved"]["counted_cash"]) == 2350
    salon.call("POST", "/closings", 422, json={**count, "day": (TODAY.date() + timedelta(days=3)).isoformat()})
    report = salon.call("GET", "/reports/sales", params={"start": today, "end": today})
    assert D(report["net_sales"]) == D("3000.50") and D(report["refunds"]) == 200 and report["invoices"] == 2
    assert {r["name"]: D(r["amount"]) for r in report["by_method"]} == {"cash": 1350, "card": D("1500.50")}
    assert {r["name"]: (D(r["amount"]), D(r["tips"])) for r in report["by_staff"]} == {
        "Sara": (1500, 50), "Not assigned": (D("1500.50"), 0)}
    assert D(report["by_day"][0]["amount"]) == D(report["net_sales"]) == sum(D(r["amount"]) for r in report["by_item"])
    assert D(salon.call("GET", "/dashboard", params={"branch_id": salon.branch["id"]})["received"]) == D("2850.50")


def test_csv_is_safe_to_open_in_excel(salon):
    customer = salon.call("POST", "/customers", 201, json={"full_name": "=HYPERLINK(1)"})
    sell(salon, customer_id=customer["id"])
    today = TODAY.date().isoformat()
    text = salon.http.get(f"/api/v1/reports/sales.csv?start={today}&end={today}").text
    assert "'=HYPERLINK(1)" in text and ",1500.50," in text


def test_billing_is_separate_for_each_salon(salon):
    other, row, rate = Salon(f"other-{next(_count)}"), product(salon), salon.call("POST", "/tax-rates", 201, json={"name": "VAT", "percent": "5"})
    invoice, (login, _, _) = sell(salon), member(salon, "staff")
    assert other.call("GET", "/invoices")["total"] == 0 and other.call("GET", "/products") == other.call("GET", "/tax-rates") == []
    other.call("GET", f"/invoices/{invoice['id']}", 404)
    pay = {"method": "cash", "amount": "1", "reason": "Theft", "idempotency_key": str(uuid4())}
    other.call("POST", f"/invoices/{invoice['id']}/refunds", 404, json=pay)
    other.call("POST", f"/invoices/{invoice['id']}/void", 404, json={"reason": "Theft"})
    other.call("PUT", f"/services/{other.service['id']}", 404, json=other.service_data("Haircut", tax_rate_id=rate["id"]))
    other.call("POST", f"/team/{login['id']}/password", 404, json={"password": PASSWORD})
    change_stock(other, row, 1, status=404)
    for extra in ({"customer_id": salon.customer["id"]}, {"branch_id": salon.branch["id"]}):
        body = {**sale(other), **extra, "expected_due": "1500.50", "payments": [], "idempotency_key": str(uuid4())}
        other.call("POST", "/invoices", 404, json=body)
    for lines in ([{"product_id": row["id"]}], [{"service_id": salon.service["id"]}],
                  [{"service_id": other.service["id"], "staff_id": salon.staff["id"]}]):
        other.call("POST", "/invoices/quote", 404, json=sale(other, lines))
    assert sell(other)["number"] == 1


@on_postgres
def test_simultaneous_sales_keep_numbers_and_stock_right(salon):
    row = product(salon, stock=5)

    def attempt(_):
        body = {**sale(salon, [{"product_id": row["id"]}]), "expected_due": "800", "idempotency_key": str(uuid4()),
                "payments": [{"method": "cash", "amount": "800"}]}
        reply = TestClient(app, headers=dict(salon.http.headers)).post("/api/v1/invoices", json=body)
        return reply.status_code, reply.json().get("number")

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(attempt, range(10)))
    assert sorted(number for code, number in results if code == 201) == [1, 2, 3, 4, 5]
    assert [code for code, _ in results].count(409) == 5 and stock(salon, row) == 0


def test_public_server_does_not_let_strangers_create_salons(monkeypatch):
    monkeypatch.setattr("app.main.settings.allow_registration", False)
    reply = TestClient(app).post("/api/v1/tenants", json={
        "name": "Stranger", "slug": "stranger", "country_code": "PK", "currency_code": "PKR",
        "timezone_id": "Asia/Karachi", "owner_email": "x@example.com", "owner_name": "Stranger",
        "owner_password": PASSWORD})
    assert reply.status_code == 403


def test_one_address_cannot_try_many_accounts():
    http = TestClient(app)
    codes = [http.post("/api/v1/auth/login", json={
        "tenant_slug": "nobody", "email": f"a{n}@example.com", "password": "x"}).status_code for n in range(61)]
    assert codes == [401] * 60 + [429]
