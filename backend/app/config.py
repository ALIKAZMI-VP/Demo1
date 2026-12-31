from typing import Literal
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict

EXAMPLE_SECRET = "change-this-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: Literal["local", "production"] = "local"
    app_name: str = "SalonSphere"  # the product name customers and salons see
    contact_email: str = "salirazakazmi@gmail.com"  # gets what visitors write on the front page
    contact_whatsapp: str = "+923002490022"  # empty hides the WhatsApp button there
    database_url: str = "postgresql+psycopg://salonsphere:change-me@localhost:5432/salonsphere"
    db_pool_size: int = 10
    jwt_secret: str = EXAMPLE_SECRET
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    data_key: str = ""  # encrypts saved WhatsApp secrets; empty uses jwt_secret
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    public_url: str = "http://localhost:5173"  # address customers open; used in email links
    smtp_host: str = ""  # empty means messages are saved but not sent
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    message_worker: bool = True
    allow_registration: bool = True  # false on a public server: salons are created with app.create_salon
    api_docs: bool = True
    rate_limit_per_minute: int = 1200  # API calls from one address, shared by everyone in a salon; 0 turns it off
    geocoder_url: str = "https://nominatim.openstreetmap.org/search"  # empty turns address search off
    cookie_secure: bool = False  # set to true when the site uses HTTPS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    whatsapp_api: str = "https://graph.facebook.com/v27.0"
    whatsapp_app_secret: str = ""  # only when all salons share one Meta app


settings = Settings()


def production_problems(s: Settings) -> list[str]:
    """What must be fixed before this copy may run on the internet."""
    password = urlsplit(s.database_url).password or ""
    checks = [
        (s.jwt_secret == EXAMPLE_SECRET or len(s.jwt_secret) < 32, "JWT_SECRET must be a private random value of 32 or more characters"),
        (not s.public_url.startswith("https://"), "PUBLIC_URL must start with https://"),
        (not s.cookie_secure, "COOKIE_SECURE must be true"),
        (s.api_docs, "API_DOCS must be false"),
        (not s.database_url.startswith("postgresql"), "DATABASE_URL must be a PostgreSQL database"),
        (password in ("", "change-me"), "The database needs its own password in DATABASE_URL"),
        (not all(origin.strip().startswith("https://") for origin in s.cors_origins.split(",")), "CORS_ORIGINS must list only your own https address"),
        (s.smtp_host not in ("", "localhost", "127.0.0.1") and s.smtp_security == "none", "SMTP_SECURITY must not be none"),
        (s.rate_limit_per_minute <= 0, "RATE_LIMIT_PER_MINUTE must be above 0"),
        (s.allow_registration and not s.smtp_host, "Set up email before ALLOW_REGISTRATION=true, so addresses are confirmed"),
    ]
    return [text for wrong, text in checks if wrong]
