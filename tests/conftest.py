"""Tests use SQLite unless TEST_DATABASE_URL names a throwaway PostgreSQL database.

Warning: the tests delete all tables in the database they use.
"""
import os
import sys

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

# Fixed values, so your own .env does not change the results.
os.environ.update(
    RATE_LIMIT_PER_MINUTE="0", SMTP_HOST="", ALLOW_REGISTRATION="true", COOKIE_SECURE="false",
    PUBLIC_URL="http://localhost:5173", ACCESS_TOKEN_MINUTES="15", REFRESH_TOKEN_DAYS="30",
    ENVIRONMENT="local", APP_NAME="SalonSphere", MESSAGE_WORKER="false", DATA_KEY="", CONTACT_EMAIL="seller@example.com", CONTACT_WHATSAPP="+923002490022", WHATSAPP_APP_SECRET="",
    JWT_SECRET="only-for-tests-0123456789-abcdefgh",
)

import pytest  # noqa: E402

from app.main import login_limit, signup_limit  # noqa: E402
from app.modules import accounts, recovery  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_login_limit():
    for limit in (login_limit, signup_limit, accounts.login_limit, recovery.email_limit):
        limit.calls.clear()
