from fastapi.testclient import TestClient
import app.database as database
from app.database import Base
from app.main import app
from app.models import AuditLog, Tenant, User
from app.seed import seed_global_data


client = TestClient(app)
TENANT = "test-salon"


def setup_module():
    Base.metadata.drop_all(database.engine)
    Base.metadata.create_all(database.engine)
    with database.SessionLocal() as db:
        seed_global_data(db)
        db.commit()
    response = client.post("/api/v1/tenants", json={
        "name": "Test Salon",
        "slug": TENANT,
        "country_code": "US",
        "currency_code": "USD",
        "timezone_id": "America/New_York",
        "owner_email": "owner@example.com",
        "owner_name": "Test Owner",
        "owner_password": "a-secure-password",
    })
    assert response.status_code == 201, response.text


def test_login_returns_tenant_scoped_token():
    response = client.post("/api/v1/auth/login", json={
        "tenant_slug": TENANT,
        "email": "owner@example.com",
        "password": "a-secure-password",
    })
    assert response.status_code == 200
    assert response.json()["access_token"]


def test_me_and_global_config_are_tenant_scoped():
    login = client.post("/api/v1/auth/login", json={
        "tenant_slug": TENANT,
        "email": "owner@example.com",
        "password": "a-secure-password",
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/me", headers=headers)
    config = client.get("/api/v1/global-config", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.com"
    assert config.status_code == 200
    assert config.json() == {
        "country_code": "US",
        "currency_code": "USD",
        "timezone_id": "America/New_York",
    }


def test_duplicate_tenant_slug_is_rejected():
    response = client.post("/api/v1/tenants", json={
        "name": "Duplicate Salon",
        "slug": TENANT,
        "country_code": "GB",
        "currency_code": "GBP",
        "timezone_id": "Europe/London",
        "owner_email": "second@example.com",
        "owner_name": "Second Owner",
        "owner_password": "another-secure-password",
    })
    assert response.status_code == 409


def test_registration_creates_audit_entry():
    with database.SessionLocal() as db:
        tenant = db.query(Tenant).filter(Tenant.slug == TENANT).one()
        audit = db.query(AuditLog).filter(AuditLog.tenant_id == tenant.id).first()
        assert audit is not None
        assert audit.action == "create"
        assert audit.entity == "tenant"


def test_cross_tenant_login_returns_only_second_tenant_config():
    response = client.post("/api/v1/tenants", json={
        "name": "Second Salon",
        "slug": "second-salon",
        "country_code": "GB",
        "currency_code": "GBP",
        "timezone_id": "Europe/London",
        "owner_email": "second-owner@example.com",
        "owner_name": "Second Owner",
        "owner_password": "another-secure-password",
    })
    assert response.status_code == 201
    login = client.post("/api/v1/auth/login", json={
        "tenant_slug": "second-salon",
        "email": "second-owner@example.com",
        "password": "another-secure-password",
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    config = client.get("/api/v1/global-config", headers=headers)
    assert config.status_code == 200
    assert config.json()["country_code"] == "GB"
    assert config.json()["currency_code"] == "GBP"


def test_root_reports_running():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "running"


def test_owner_cannot_read_audit_without_permission():
    login = client.post("/api/v1/auth/login", json={
        "tenant_slug": TENANT,
        "email": "owner@example.com",
        "password": "a-secure-password",
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/audit", headers=headers).status_code == 403
