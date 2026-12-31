"""Make or repair the login that manages all salons: python -m app.make_admin"""
from getpass import getpass

from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine
from app.models import RefreshToken, Role, Tenant, User, UserRole, utc_now
from app.modules.signup import PLATFORM
from app.security import hash_password
from app.seed import seed_global_data


def make_admin(db: Session, email: str, name: str, password: str) -> bool:
    """A login that belongs to no salon. For an existing one, only the name and password change. True when it is new."""
    seed_global_data(db)
    home = db.query(Tenant).filter(Tenant.slug == PLATFORM).first()
    if not home:
        home = Tenant(name="System administration", slug=PLATFORM, country_code="PK", currency_code="PKR",
                      timezone_id="Asia/Karachi")
        db.add(home)
        db.flush()
    user = db.query(User).filter(User.tenant_id == home.id, User.email == email).first()
    new = user is None
    if new:
        user = User(tenant_id=home.id, email=email, email_verified_at=utc_now())
        db.add(user)
    user.full_name, user.password_hash, user.is_active = name, hash_password(password), True
    db.flush()
    role = db.query(Role).filter(Role.name == "super_admin").one()
    if not db.get(UserRole, (user.id, role.id)):
        db.add(UserRole(user_id=user.id, role_id=role.id))
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": utc_now()})
    db.commit()
    return new


def main() -> None:
    print("This makes the super admin login, which manages all salons. Use an email you control.")
    print("If the login exists already, this sets a new password.\n")
    name, email = input("Your full name: ").strip(), input("Email: ").strip().lower()
    if len(name) < 2 or "@" not in email:
        raise SystemExit("Enter a name and a valid email address.")
    password = getpass("New password (12 to 128 characters, not shown while typing): ")
    if not 12 <= len(password) <= 128:
        raise SystemExit("It must be 12 to 128 characters.")
    if password != getpass("Repeat the password: "):
        raise SystemExit("The passwords do not match.")
    with Session(engine) as db:
        new = make_admin(db, email, name, password)
    print(f"{'Created' if new else 'Updated'}. Sign in at {settings.public_url.rstrip('/')}/login/admin")


if __name__ == "__main__":
    main()
