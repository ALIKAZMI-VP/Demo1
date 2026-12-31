"""Create a salon and its owner login from the server: python -m app.create_salon"""
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine
from app.main import create_salon
from app.schemas import TenantCreate
from app.seed import REGIONS, seed_global_data

COUNTRIES = {country["code"]: country for country in REGIONS["countries"]}


def ask(label: str, default: str = "") -> str:
    while True:
        value = input(f"{label}{f' [{default}]' if default else ''}: ").strip() or default
        if value:
            return value


def ask_password() -> str:
    while True:
        password = getpass(f"New {settings.app_name} password (12 to 128 characters): ")
        if not 12 <= len(password) <= 128:
            print("It must be 12 to 128 characters.")
        elif password != getpass("Repeat the password: "):
            print("The passwords do not match.")
        else:
            return password


def main() -> None:
    name = ask("Salon name")
    slug = ask("Salon code (a-z, 0-9 and -)").lower()
    country = ask("Country, as a two-letter code such as PK, AE or GB", "PK").upper()
    if country not in COUNTRIES:
        raise SystemExit("Unknown country.")
    owner, email = ask("Owner full name"), ask("Owner email")
    try:
        payload = TenantCreate(name=name, slug=slug, country_code=country, currency_code=COUNTRIES[country]["currency"],
                               timezone_id=COUNTRIES[country]["timezone"], owner_name=owner, owner_email=email,
                               owner_password=ask_password())
        with Session(engine, expire_on_commit=False) as db:
            seed_global_data(db)
            create_salon(db, payload)
    except ValidationError as error:
        raise SystemExit("\n".join(f"{item['loc'][-1]}: {item['msg']}" for item in error.errors()))
    except HTTPException as error:
        raise SystemExit(error.detail)
    print(f"Created '{name}'. Sign in with salon code '{slug}' and email '{email}'.")


if __name__ == "__main__":
    main()
