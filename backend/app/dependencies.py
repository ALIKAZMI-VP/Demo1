from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID

from app.database import get_db
from app.models import Permission, Role, RolePermission, Tenant, User, UserRole
from app.security import decode_token


def get_current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    try:
        payload = decode_token(authorization.split(" ", 1)[1])
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.get(User, UUID(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or unknown user")
    if str(user.tenant_id) != payload.get("tenant_id"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant mismatch")
    if db.get(Tenant, user.tenant_id).status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This salon is suspended")
    return user


def require_permission(permission_code: str):
    def guard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
        role_ids = [
            role_id
            for (role_id,) in db.query(UserRole.role_id).filter(UserRole.user_id == user.id)
        ]
        role_names = [row[0] for row in db.query(Role.name).filter(Role.id.in_(role_ids))]
        if "super_admin" in role_names:
            return user
        permission_ids = db.query(RolePermission.permission_id).filter(RolePermission.role_id.in_(role_ids))
        allowed = db.query(Permission).filter(
            Permission.id.in_(permission_ids),
            Permission.code == permission_code,
        ).first()
        if allowed:
            return user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Missing permission: {permission_code}")
    return guard
