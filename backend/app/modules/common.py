"""Helpers shared by the salon modules."""
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, PlainSerializer, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.models import Country, Currency, TaxRate, Tenant, User


def _blank_to_none(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


def optional_text(max_length: int):
    return Annotated[Annotated[str, Field(max_length=max_length)] | None, BeforeValidator(_blank_to_none)]


OptionalEmail = Annotated[EmailStr | None, BeforeValidator(_blank_to_none)]
ClockTime = Annotated[time, PlainSerializer(lambda value: value.strftime("%H:%M"), return_type=str)]
# Money travels as text, for example "1500.00", so no floating point is involved.
Money = Annotated[Decimal, PlainSerializer(lambda value: f"{value:f}", return_type=str)]


@dataclass(frozen=True)
class Visitor:
    """Someone using the public booking pages. Has a salon but no login."""

    tenant_id: UUID
    id: None = None


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DayHours(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    weekday: int = Field(ge=0, le=6, description="Monday is 0")
    opens: ClockTime
    closes: ClockTime

    @model_validator(mode="after")
    def check(self):
        if self.opens.tzinfo or self.closes.tzinfo:
            raise ValueError("Hours must not include a time zone")
        if self.closes <= self.opens:
            raise ValueError("Closing time must be after opening time")
        return self


def check_unique_days(hours: list[DayHours]) -> list[DayHours]:
    if len({day.weekday for day in hours}) != len(hours):
        raise ValueError("Each weekday can only appear once")
    return hours


def get_owned(db: Session, model, entity_id: UUID, tenant_id: UUID, label: str, lock: bool = False):
    """Load a record only if it belongs to the caller's salon."""
    query = db.query(model).filter(model.id == entity_id, model.tenant_id == tenant_id)
    if lock:
        query = query.populate_existing().with_for_update(of=model)
    entity = query.first()
    if not entity:
        raise HTTPException(404, f"{label} not found")
    return entity


def replace_hours(entity, hours_model, hours: list[DayHours]) -> None:
    wanted = {day.weekday: day for day in hours}
    existing = {row.weekday: row for row in entity.hours}
    for weekday, row in existing.items():
        if weekday not in wanted:
            entity.hours.remove(row)
    for weekday, day in wanted.items():
        if weekday in existing:
            existing[weekday].opens, existing[weekday].closes = day.opens, day.closes
        else:
            entity.hours.append(hours_model(weekday=weekday, opens=day.opens, closes=day.closes))


def check_tax_rate(db: Session, user: User, tax_rate_id: UUID | None) -> None:
    if tax_rate_id:
        get_owned(db, TaxRate, tax_rate_id, user.tenant_id, "Tax rate")


def save(db: Session, conflict: str) -> None:
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, conflict) from error


def audit(db: Session, request: Request, user: "User | Visitor", action: str, entity: str, entity_id: UUID,
          old: dict | None = None, new: dict | None = None) -> None:
    if old and new:  # record only what changed
        changed = {key for key in new if old.get(key) != new[key]}
        old, new = {k: old.get(k) for k in changed}, {k: new[k] for k in changed}
    write_audit(db, action=action, entity=entity, entity_id=entity_id, tenant_id=user.tenant_id,
                user_id=user.id, old_values=old, new_values=new, request=request)


def normalize_phone(db: Session, user: User, phone: str | None) -> str | None:
    """Return E.164. Local numbers get the calling code of the salon's country."""
    if not phone:
        return None
    digits = re.sub(r"[\s().\-]", "", phone)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not digits.startswith("+"):
        country_code = db.get(Tenant, user.tenant_id).country_code
        prefix = db.query(Country.phone_prefix).filter(Country.code == country_code).scalar()
        digits = prefix + digits.removeprefix("0")
    if not re.fullmatch(r"\+[1-9]\d{6,14}", digits):
        raise HTTPException(422, "Enter a valid phone number, for example +923001234567")
    return digits


def tenant_currency(db: Session, user: User) -> Currency:
    code = db.get(Tenant, user.tenant_id).currency_code
    return db.query(Currency).filter(Currency.code == code).one()


def lock_tenant(db: Session, tenant_id: UUID) -> None:
    """Let one sale or stock change at a time run in a salon, so numbers and stock stay correct."""
    db.query(Tenant.id).filter(Tenant.id == tenant_id).with_for_update(key_share=True).one()


def check_decimals(value: Decimal, currency: Currency, label: str) -> None:
    if value != round(value, currency.decimal_places):
        raise HTTPException(422, f"{label} can have at most {currency.decimal_places} decimal places")


def as_utc(value: datetime) -> datetime:
    """SQLite returns UTC values without a time zone; PostgreSQL returns them with one."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def to_local(value: datetime, zone: ZoneInfo) -> str:
    return as_utc(value).astimezone(zone).strftime("%Y-%m-%dT%H:%M")
