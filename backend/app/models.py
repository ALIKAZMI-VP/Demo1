import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    DDL,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    JSON,
    Text,
    Time,
    UniqueConstraint,
    event,
    func,
    literal_column,
    false,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class Country(Base, TimestampMixin):
    __tablename__ = "countries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(2), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    phone_prefix: Mapped[str] = mapped_column(String(8))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Currency(Base, TimestampMixin):
    __tablename__ = "currencies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(3), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    symbol: Mapped[str] = mapped_column(String(10))
    decimal_places: Mapped[int] = mapped_column(Integer, default=2)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class TimeZone(Base, TimestampMixin):
    __tablename__ = "time_zones"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    identifier: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    utc_offset: Mapped[str] = mapped_column(String(20), default="UTC")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Tenant(Base, TimestampMixin):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="active")
    country_code: Mapped[str] = mapped_column(String(2), ForeignKey("countries.code"))
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    timezone_id: Mapped[str] = mapped_column(String(100), ForeignKey("time_zones.identifier"))
    users: Mapped[list["User"]] = relationship(back_populates="tenant")


class Role(Base, TimestampMixin):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Permission(Base, TimestampMixin):
    __tablename__ = "permissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
        UniqueConstraint("tenant_id", "staff_id", name="uq_users_tenant_staff"),
        ForeignKeyConstraint(["tenant_id", "staff_id"], ["staff.tenant_id", "staff.id"], name="fk_users_staff", use_alter=True),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The person on the Staff page this login belongs to. Opens "My day".
    staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    tenant: Mapped["Tenant"] = relationship(back_populates="users")


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id"), primary_key=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(Integer, ForeignKey("permissions.id"), primary_key=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity: Mapped[str] = mapped_column(String(100), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    old_values: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_values: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)



class RefreshToken(Base):
    """One row per issued refresh token. Only the hash is stored."""

    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Exactly one of these: a salon user, or a customer account.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True, nullable=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_accounts.id", ondelete="CASCADE"), index=True, nullable=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TenantOwned(TimestampMixin):
    """Primary key and tenant for salon data.

    Each table also has UNIQUE (tenant_id, id), so child tables can use composite
    foreign keys and the database itself rejects links between two salons.
    """

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))


def tenant_fk(column: str, target: str, **kwargs) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], **kwargs)


class Branch(Base, TenantOwned):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_branches_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_branches_tenant_name"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="ck_branches_position"),
    )
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)  # public chat number
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country_code: Mapped[str] = mapped_column(String(2), ForeignKey("countries.code"))
    timezone_id: Mapped[str] = mapped_column(String(100))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    special_days: Mapped[list["SpecialDay"]] = relationship(viewonly=True, order_by="SpecialDay.day")
    hours: Mapped[list["BranchHours"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="BranchHours.weekday"
    )


class BranchHours(Base):
    __tablename__ = "branch_hours"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_branch_hours_weekday"),
        CheckConstraint("closes > opens", name="ck_branch_hours_order"),
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), primary_key=True
    )
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)  # Monday is 0
    opens: Mapped[time] = mapped_column(Time)
    closes: Mapped[time] = mapped_column(Time)


class SpecialDay(Base, TenantOwned):
    """A holiday (no hours) or a day with different opening hours."""

    __tablename__ = "special_days"
    __table_args__ = (
        UniqueConstraint("branch_id", "day", name="uq_special_days_branch_day"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("(opens IS NULL AND closes IS NULL) OR closes > opens", name="ck_special_days_order"),
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    day: Mapped[date] = mapped_column(Date)
    opens: Mapped[time | None] = mapped_column(Time, nullable=True)
    closes: Mapped[time | None] = mapped_column(Time, nullable=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)


class Service(Base, TenantOwned):
    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_services_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_services_tenant_name"),
        CheckConstraint("duration_minutes > 0", name="ck_services_duration"),
        CheckConstraint("buffer_minutes >= 0", name="ck_services_buffer"),
        CheckConstraint("price >= 0", name="ck_services_price"),
        tenant_fk("tax_rate_id", "tax_rates", name="fk_services_tax_rate"),
    )
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=0)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tax_rate: Mapped["TaxRate | None"] = relationship(viewonly=True, lazy="joined")
    branch_terms: Mapped[list["BranchService"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class BranchService(Base):
    """Only for branches that differ: not offered there, or offered at another price."""

    __tablename__ = "branch_services"
    __table_args__ = (
        tenant_fk("service_id", "services", ondelete="CASCADE"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("price >= 0", name="ck_branch_services_price"),
    )
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    offered: Mapped[bool] = mapped_column(Boolean, default=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)


class StaffService(Base):
    __tablename__ = "staff_services"
    __table_args__ = (
        tenant_fk("staff_id", "staff", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class StaffHours(Base):
    __tablename__ = "staff_hours"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_staff_hours_weekday"),
        CheckConstraint("closes > opens", name="ck_staff_hours_order"),
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("staff.id", ondelete="CASCADE"), primary_key=True
    )
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)  # Monday is 0
    opens: Mapped[time] = mapped_column(Time)
    closes: Mapped[time] = mapped_column(Time)


class Staff(Base, TenantOwned):
    __tablename__ = "staff"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_staff_tenant_id"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("service_commission BETWEEN 0 AND 100 AND product_commission BETWEEN 0 AND 100",
                        name="ck_staff_commission"),
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    service_commission: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=0, server_default="0")
    product_commission: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=0, server_default="0")
    # Only approved leave takes someone out of the calendar.
    leave: Mapped[list["StaffLeave"]] = relationship(
        viewonly=True, order_by="StaffLeave.starts_on",
        primaryjoin="and_(Staff.id == foreign(StaffLeave.staff_id), StaffLeave.status == 'approved')")
    whatsapp_alerts: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    full_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    hours: Mapped[list["StaffHours"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="StaffHours.weekday"
    )
    service_links: Mapped[list["StaffService"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class StaffLeave(Base, TenantOwned):
    __tablename__ = "staff_leave"
    __table_args__ = (
        tenant_fk("staff_id", "staff"),
        CheckConstraint("ends_on >= starts_on", name="ck_staff_leave_order"),
        CheckConstraint("status IN ('approved', 'requested', 'declined')", name="ck_staff_leave_status"),
        Index("ix_staff_leave_staff", "tenant_id", "staff_id", "ends_on"),
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="approved", server_default="approved")


class Attendance(Base, TenantOwned):
    __tablename__ = "attendance"
    __table_args__ = (
        tenant_fk("staff_id", "staff"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("clock_out > clock_in", name="ck_attendance_order"),
        Index("ix_attendance_clock_in", "tenant_id", "clock_in"),
        Index("uq_attendance_open", "staff_id", unique=True, postgresql_where=literal_column("clock_out IS NULL"),
              sqlite_where=literal_column("clock_out IS NULL")),
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    clock_in: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    clock_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class CustomerAccount(Base, TimestampMixin):
    """A customer's own login. Works at every salon, so it belongs to no tenant."""

    __tablename__ = "customer_accounts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmailToken(Base):
    """One-time links for confirming an address or choosing a new password. Only the hash is stored."""

    __tablename__ = "email_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purpose: Mapped[str] = mapped_column(String(10))  # verify or reset
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True, nullable=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_accounts.id", ondelete="CASCADE"), index=True, nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Favorite(Base):
    __tablename__ = "favorites"
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Customer(Base, TenantOwned):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        UniqueConstraint("tenant_id", "phone", name="uq_customers_tenant_phone"),
        CheckConstraint("points >= 0", name="ck_customers_points"),
        UniqueConstraint("tenant_id", "account_id", name="uq_customers_tenant_account"),
        Index("ix_customers_tenant_name", "tenant_id", "full_name"),
    )
    full_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    email_updates: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    whatsapp_updates: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # asked and agreed
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_accounts.id", ondelete="SET NULL", name="fk_customers_account"), nullable=True
    )

    @property
    def has_account(self) -> bool:
        return self.account_id is not None

    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Appointment(Base, TenantOwned):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_appointments_tenant_id"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("staff_id", "staff"),
        tenant_fk("customer_id", "customers"),
        CheckConstraint("ends_at > starts_at AND blocked_until >= ends_at", name="ck_appointments_order"),
        CheckConstraint(
            "status IN ('booked', 'confirmed', 'checked_in', 'completed', 'cancelled', 'no_show')",
            name="ck_appointments_status",
        ),
        Index("ix_appointments_branch_start", "tenant_id", "branch_id", "starts_at"),
        Index("ix_appointments_customer", "tenant_id", "customer_id"),
        # PostgreSQL refuses overlapping active bookings for one staff member,
        # whatever the application does.
        ExcludeConstraint(
            (literal_column("staff_id"), "="),
            (func.tstzrange(literal_column("starts_at"), literal_column("blocked_until")), "&&"),
            where=literal_column("status NOT IN ('cancelled', 'no_show')"),
            using="gist",
            name="ex_appointments_staff_overlap",
        ).ddl_if(dialect="postgresql"),
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    staff_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    blocked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # ends_at plus buffer
    status: Mapped[str] = mapped_column(String(20), default="booked")
    total_price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    source: Mapped[str] = mapped_column(String(10), default="salon", server_default="salon")  # or "online"
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)  # given when booking online
    contact_whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)  # agreed when booking online
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_accounts.id", ondelete="SET NULL", name="fk_appointments_account"),
        nullable=True, index=True,
    )
    review: Mapped["Review | None"] = relationship(viewonly=True, lazy="selectin", uselist=False)
    customer_rating: Mapped["CustomerRating | None"] = relationship(viewonly=True, lazy="selectin", uselist=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    branch: Mapped["Branch"] = relationship(viewonly=True, lazy="joined")
    staff: Mapped["Staff"] = relationship(viewonly=True, lazy="joined")
    customer: Mapped["Customer"] = relationship(viewonly=True, lazy="joined")
    lines: Mapped[list["AppointmentService"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="AppointmentService.position"
    )
    invoice: Mapped["Invoice | None"] = relationship(
        viewonly=True, lazy="selectin", uselist=False,
        primaryjoin="and_(Appointment.id == foreign(Invoice.appointment_id), Invoice.voided_at.is_(None))",
    )


class AppointmentService(Base):
    """Name, price and length are copied, so later service edits do not change old bookings."""

    __tablename__ = "appointment_services"
    __table_args__ = (
        tenant_fk("appointment_id", "appointments", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
    )
    appointment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    duration_minutes: Mapped[int] = mapped_column(Integer)


class TaxRate(Base, TenantOwned):
    __tablename__ = "tax_rates"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_tax_rates_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_tax_rates_tenant_name"),
        CheckConstraint("percent >= 0 AND percent <= 100", name="ck_tax_rates_percent"),
    )
    name: Mapped[str] = mapped_column(String(100))
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    inclusive: Mapped[bool] = mapped_column(Boolean, default=False)  # already part of the price
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Product(Base, TenantOwned):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_products_tenant_name"),
        UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        tenant_fk("tax_rate_id", "tax_rates"),
        CheckConstraint("price >= 0", name="ck_products_price"),
    )
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sku: Mapped[str | None] = mapped_column(String(60), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    low_stock_at: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tax_rate: Mapped["TaxRate | None"] = relationship(viewonly=True, lazy="joined")
    stock: Mapped[list["ProductStock"]] = relationship(viewonly=True, lazy="selectin")


class ProductStock(Base):
    __tablename__ = "product_stock"
    __table_args__ = (
        tenant_fk("product_id", "products"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("quantity >= 0", name="ck_product_stock_quantity"),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    quantity: Mapped[int] = mapped_column(Integer, default=0)


class Invoice(Base, TenantOwned):
    """Amounts are fixed when the invoice is issued. created_at is the time of sale."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_invoices_tenant_id"),
        UniqueConstraint("tenant_id", "number", name="uq_invoices_tenant_number"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_invoices_tenant_key"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("customer_id", "customers"),
        tenant_fk("appointment_id", "appointments"),
        tenant_fk("tip_staff_id", "staff"),
        CheckConstraint("total >= 0 AND tip >= 0 AND discount >= 0", name="ck_invoices_amounts"),
        Index("ix_invoices_branch_created", "tenant_id", "branch_id", "created_at"),
        Index("ix_invoices_customer", "tenant_id", "customer_id"),
        Index("uq_invoices_open_appointment", "appointment_id", unique=True,
              postgresql_where=literal_column("voided_at IS NULL"), sqlite_where=literal_column("voided_at IS NULL")),
    )
    number: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 3))  # after discount, with tax, without tip
    tip: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tip_staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Both are already part of discount.
    member_discount: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    points_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    points_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    points_earned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    loyalty_spend: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    branch: Mapped["Branch"] = relationship(viewonly=True, lazy="joined")
    customer: Mapped["Customer | None"] = relationship(viewonly=True, lazy="joined")
    lines: Mapped[list["InvoiceLine"]] = relationship(lazy="selectin", order_by="InvoiceLine.position")
    payments: Mapped[list["Payment"]] = relationship(lazy="selectin", order_by="Payment.created_at")


ONE_ITEM = (
    "(CASE WHEN service_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN product_id IS NULL THEN 0 ELSE 1 END)"
    " + (CASE WHEN plan_id IS NULL THEN 0 ELSE 1 END) = 1"
)


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        tenant_fk("invoice_id", "invoices"),
        tenant_fk("service_id", "services"),
        tenant_fk("product_id", "products"),
        tenant_fk("staff_id", "staff"),
        CheckConstraint("quantity > 0", name="ck_invoice_lines_quantity"),
        tenant_fk("plan_id", "plans", name="fk_invoice_lines_plan"),
        tenant_fk("customer_plan_id", "customer_plans", name="fk_invoice_lines_customer_plan"),
        CheckConstraint(ONE_ITEM, name="ck_invoice_lines_item"),
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)  # a plan being sold
    # The customer's plan that paid for this service in advance.
    customer_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tax_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, default=False)
    commission: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class Payment(Base):
    """Money received (payment) or given back (refund). Rows are never changed."""

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_payments_tenant_key"),
        tenant_fk("invoice_id", "invoices"),
        CheckConstraint("amount > 0", name="ck_payments_amount"),
        CheckConstraint("kind IN ('payment', 'refund')", name="ck_payments_kind"),
        Index("ix_payments_tenant_created", "tenant_id", "created_at"),
        Index("ix_payments_invoice", "invoice_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        tenant_fk("product_id", "products"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("invoice_id", "invoices"),
        Index("ix_stock_movements_product", "tenant_id", "product_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    change: Mapped[int] = mapped_column(Integer)
    balance: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Plan(Base, TenantOwned):
    """Something sold in advance: a membership with discounts, a package of prepaid services, or both."""

    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_plans_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_plans_tenant_name"),
        tenant_fk("tax_rate_id", "tax_rates"),
        CheckConstraint("price >= 0 AND valid_months > 0", name="ck_plans_amounts"),
        CheckConstraint("service_discount BETWEEN 0 AND 100 AND product_discount BETWEEN 0 AND 100",
                        name="ck_plans_discounts"),
    )
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    valid_months: Mapped[int] = mapped_column(Integer)
    service_discount: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=0)
    product_discount: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tax_rate: Mapped["TaxRate | None"] = relationship(viewonly=True, lazy="joined")
    services: Mapped[list["PlanService"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class PlanService(Base):
    __tablename__ = "plan_services"
    __table_args__ = (
        tenant_fk("plan_id", "plans", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
        CheckConstraint("quantity > 0", name="ck_plan_services_quantity"),
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    quantity: Mapped[int] = mapped_column(Integer)


class CustomerPlan(Base, TenantOwned):
    """A plan a customer bought. Terms are copied, so later edits to the plan do not change it."""

    __tablename__ = "customer_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customer_plans_tenant_id"),
        tenant_fk("customer_id", "customers"),
        tenant_fk("plan_id", "plans"),
        tenant_fk("invoice_id", "invoices"),
        CheckConstraint("ends_on >= starts_on", name="ck_customer_plans_dates"),
        Index("ix_customer_plans_customer", "tenant_id", "customer_id"),
        Index("ix_customer_plans_ends", "tenant_id", "ends_on"),
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(180))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)  # the last day it can be used
    service_discount: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    product_discount: Mapped[Decimal] = mapped_column(Numeric(6, 3))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    customer: Mapped["Customer"] = relationship(viewonly=True, lazy="joined")
    services: Mapped[list["CustomerPlanService"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class CustomerPlanService(Base):
    __tablename__ = "customer_plan_services"
    __table_args__ = (
        tenant_fk("customer_plan_id", "customer_plans", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
        CheckConstraint("used >= 0 AND used <= total", name="ck_customer_plan_services_used"),
    )
    customer_plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    total: Mapped[int] = mapped_column(Integer)
    used: Mapped[int] = mapped_column(Integer, default=0)
    service: Mapped["Service"] = relationship(viewonly=True, lazy="joined")


class PointEntry(Base):
    __tablename__ = "point_entries"
    __table_args__ = (
        tenant_fk("customer_id", "customers"),
        tenant_fk("invoice_id", "invoices"),
        Index("ix_point_entries_customer", "tenant_id", "customer_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    change: Mapped[int] = mapped_column(Integer)
    balance: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CashClosing(Base, TenantOwned):
    __tablename__ = "cash_closings"
    __table_args__ = (
        UniqueConstraint("branch_id", "day", name="uq_cash_closings_branch_day"),
        tenant_fk("branch_id", "branches"),
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    day: Mapped[date] = mapped_column(Date)
    opening_cash: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    cash_movement: Mapped[Decimal] = mapped_column(Numeric(14, 3))  # cash payments minus cash refunds
    counted_cash: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    closed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class TenantSettings(Base):
    __tablename__ = "tenant_settings"
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), primary_key=True)
    online_booking: Mapped[bool] = mapped_column(Boolean, default=False)
    booking_notice_hours: Mapped[int] = mapped_column(Integer, default=2)
    booking_window_days: Mapped[int] = mapped_column(Integer, default=60)
    change_notice_hours: Mapped[int] = mapped_column(Integer, default=12)
    customer_emails: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_hours: Mapped[int] = mapped_column(Integer, default=24)  # 0 turns reminders off
    alert_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # One point for each loyalty_spend paid; each point is worth point_value. 0 turns them off.
    loyalty_spend: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    point_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    listed: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())  # shown in the salon search
    guest_booking: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    about: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    staff_see_phones: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Photo(Base, TenantOwned):
    """Re-encoded pictures. Kept in the database, so the normal backup includes them."""

    __tablename__ = "photos"
    __table_args__ = (Index("ix_photos_tenant", "tenant_id", "kind", "created_at"),)
    kind: Mapped[str] = mapped_column(String(10))  # logo or gallery
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class Review(Base, TenantOwned):
    """What the customer thought of one visit. Shown on the salon's public page."""

    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("appointment_id", name="uq_reviews_appointment"),
        tenant_fk("appointment_id", "appointments"),
        tenant_fk("branch_id", "branches"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        Index("ix_reviews_branch", "tenant_id", "branch_id", "created_at"),
    )
    appointment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    branch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    author: Mapped[str] = mapped_column(String(210))  # already shortened for the public
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    reply: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class CustomerRating(Base, TenantOwned):
    """What the salon thought of the customer. Never leaves the salon."""

    __tablename__ = "customer_ratings"
    __table_args__ = (
        UniqueConstraint("appointment_id", name="uq_customer_ratings_appointment"),
        tenant_fk("appointment_id", "appointments"),
        tenant_fk("customer_id", "customers"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_customer_ratings_rating"),
        Index("ix_customer_ratings_customer", "tenant_id", "customer_id"),
    )
    appointment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    rating: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


Customer.rating = column_property(
    select(func.avg(CustomerRating.rating)).where(CustomerRating.customer_id == Customer.id)
    .correlate_except(CustomerRating).scalar_subquery()
)


class Notification(Base):
    """Outgoing email. The row is saved with the booking, then sent in the background."""

    __tablename__ = "notifications"
    __table_args__ = (
        tenant_fk("appointment_id", "appointments"),
        CheckConstraint(
            "status IN ('pending', 'sent', 'not_sent', 'failed', 'skipped')", name="ck_notifications_status"
        ),
        Index("ix_notifications_due", "status", "next_attempt_at"),
        Index("ix_notifications_tenant_created", "tenant_id", "created_at"),
        Index("uq_notifications_reminder", "appointment_id", "for_start", unique=True,
              postgresql_where=literal_column("kind = 'reminder'"), sqlite_where=literal_column("kind = 'reminder'")),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Empty for account emails, which belong to no salon.
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=True)
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    for_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recipient: Mapped[str] = mapped_column(String(255))
    sender_name: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Enquiry(Base):
    """What a visitor wrote on the front page. Belongs to the person who runs the system, not to a salon."""

    __tablename__ = "enquiries"
    __table_args__ = (CheckConstraint("status IN ('new', 'done')", name="ck_enquiries_status"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    salon: Mapped[str | None] = mapped_column(String(200), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class WhatsAppAccount(Base, TimestampMixin):
    """A salon's own number on the official WhatsApp Business Platform. Secrets are encrypted."""

    __tablename__ = "whatsapp_accounts"
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), primary_key=True)
    phone_number_id: Mapped[str] = mapped_column(String(40), unique=True)
    waba_id: Mapped[str] = mapped_column(String(40))
    display_phone: Mapped[str] = mapped_column(String(30))
    token: Mapped[str] = mapped_column(Text)
    app_secret: Mapped[str | None] = mapped_column(Text, nullable=True)  # empty: the server's own Meta app
    language: Mapped[str] = mapped_column(String(5), default="en")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    customer_messages: Mapped[bool] = mapped_column(Boolean, default=True)
    staff_alerts: Mapped[bool] = mapped_column(Boolean, default=True)
    last_webhook_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)


class WhatsAppChat(Base, TenantOwned):
    """One conversation. WhatsApp may hide the phone number and send only a user ID."""

    __tablename__ = "whatsapp_chats"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_whatsapp_chats_tenant_id"),
        UniqueConstraint("tenant_id", "wa_id", name="uq_whatsapp_chats_phone"),
        UniqueConstraint("tenant_id", "user_id", name="uq_whatsapp_chats_user"),
        tenant_fk("customer_id", "customers"),
        CheckConstraint("wa_id IS NOT NULL OR user_id IS NOT NULL", name="ck_whatsapp_chats_address"),
        Index("ix_whatsapp_chats_recent", "tenant_id", "last_message_at"),
        Index("ix_whatsapp_chats_customer", "tenant_id", "customer_id"),
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    wa_id: Mapped[str | None] = mapped_column(String(20), nullable=True)  # phone number, digits only
    user_id: Mapped[str | None] = mapped_column(String(150), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    unread: Mapped[int] = mapped_column(Integer, default=0)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)  # they wrote STOP
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    customer: Mapped["Customer | None"] = relationship(viewonly=True, lazy="joined")


class WhatsAppMessage(Base, TenantOwned):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        tenant_fk("chat_id", "whatsapp_chats"),
        tenant_fk("appointment_id", "appointments"),
        UniqueConstraint("tenant_id", "wamid", name="uq_whatsapp_messages_wamid"),
        UniqueConstraint("tenant_id", "request_key", name="uq_whatsapp_messages_key"),
        CheckConstraint("status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed', 'skipped')",
                        name="ck_whatsapp_messages_status"),
        Index("ix_whatsapp_messages_chat", "chat_id", "created_at"),
        Index("ix_whatsapp_messages_due", "status", "next_attempt_at"),
        Index("uq_whatsapp_messages_reminder", "appointment_id", "for_start", unique=True,
              postgresql_where=literal_column("kind = 'reminder'"), sqlite_where=literal_column("kind = 'reminder'")),
    )
    chat_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(20))  # chat, or why it was sent automatically
    body: Mapped[str] = mapped_column(Text)
    template: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    media_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    media_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    wamid: Mapped[str | None] = mapped_column(String(200), nullable=True)
    request_key: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    for_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


event.listen(
    Base.metadata,
    "before_create",
    DDL("CREATE EXTENSION IF NOT EXISTS btree_gist").execute_if(dialect="postgresql"),
)
