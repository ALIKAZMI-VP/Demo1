import json
from pathlib import Path
from zoneinfo import available_timezones

from sqlalchemy.orm import Session

from app.models import Country, Currency, Permission, Role, RolePermission, TimeZone

# Countries with their calling code, main currency and main time zone.
REGIONS = json.loads((Path(__file__).parent / "data" / "regions.json").read_text(encoding="utf-8"))


def seed_global_data(db: Session) -> None:
    known = {code for (code,) in db.query(Country.code)}
    db.add_all(Country(code=c["code"], name=c["name"], phone_prefix=c["phone"]) for c in REGIONS["countries"]
               if c["code"] not in known)
    known = {code for (code,) in db.query(Currency.code)}
    db.add_all(Currency(code=c["code"], name=c["name"], symbol=c["symbol"], decimal_places=c["decimals"])
               for c in REGIONS["currencies"] if c["code"] not in known)
    known = {identifier for (identifier,) in db.query(TimeZone.identifier)}
    db.add_all(TimeZone(identifier=zone) for zone in sorted(available_timezones() - known) if zone != "localtime")

    permissions = [
        ("tenant.manage", "Manage tenant settings"),
        ("users.manage", "Manage users"),
        ("audit.read", "Read audit logs"),
        ("workspace.read", "View the salon workspace"),
        ("catalog.manage", "Manage branches, services and staff"),
        ("customers.manage", "Manage customers"),
        ("appointments.manage", "Manage appointments"),
        ("billing.manage", "Make sales and take payments"),
        ("billing.adjust", "Give discounts, refund and void"),
        ("reports.read", "View reports"),
        ("platform.manage", "Manage all salons"),
        ("own.work", "See and update your own appointments"),
    ]
    for code, description in permissions:
        if not db.query(Permission).filter(Permission.code == code).first():
            db.add(Permission(code=code, description=description))

    for role_name in ("super_admin", "tenant_owner", "manager", "staff", "stylist", "customer"):
        if not db.query(Role).filter(Role.name == role_name).first():
            db.add(Role(name=role_name))
    db.flush()

    super_admin = db.query(Role).filter(Role.name == "super_admin").one()
    all_permissions = db.query(Permission).all()
    for permission in all_permissions:
        if not db.query(RolePermission).filter_by(role_id=super_admin.id, permission_id=permission.id).first():
            db.add(RolePermission(role_id=super_admin.id, permission_id=permission.id))
    front_desk = ("workspace.read", "customers.manage", "appointments.manage", "billing.manage", "own.work")
    management = ("catalog.manage", "billing.adjust", "reports.read")
    grants = {
        "tenant_owner": ("tenant.manage", "users.manage", *management, *front_desk),
        "manager": (*management, *front_desk),
        "staff": front_desk,
        "stylist": ("own.work",),
    }
    for role_name, codes in grants.items():
        role = db.query(Role).filter(Role.name == role_name).one()
        for code in codes:
            permission = db.query(Permission).filter(Permission.code == code).one()
            if not db.query(RolePermission).filter_by(role_id=role.id, permission_id=permission.id).first():
                db.add(RolePermission(role_id=role.id, permission_id=permission.id))
