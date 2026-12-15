"""MongoDB-backed authentication, role-based access control, and account service."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.database.mongodb import get_audit_events_col, get_users_col
from app.schemas.auth import UserCreate, UserResponse


ALLOWED_ROLES = {"Doctor", "Receptionist", "Admin"}


def utc_iso_now() -> str:
    """Return a timezone-aware UTC timestamp as an ISO string."""
    return datetime.now(timezone.utc).isoformat()


def seed_default_accounts() -> None:
    """Seed standard development accounts in development and test environments only."""
    if settings.ENVIRONMENT.lower() not in {"development", "dev", "test"}:
        return

    col = get_users_col()
    default_accounts = [
        {
            "user_id": "USR-DOC-001",
            "email": "doctor@medqueue.org",
            "full_name": "Dr. Sarah Rao, MD",
            "password": "doctor123",
            "role": "Doctor",
            "department": "General Medicine",
        },
        {
            "user_id": "USR-REC-001",
            "email": "receptionist@medqueue.org",
            "full_name": "Priya Sharma",
            "password": "receptionist123",
            "role": "Receptionist",
            "department": "Patient Registration",
        },
        {
            "user_id": "USR-ADM-001",
            "email": "admin@medqueue.org",
            "full_name": "System Administrator",
            "password": "admin123",
            "role": "Admin",
            "department": "Clinical Informatics",
        },
    ]

    for account in default_accounts:
        email = account["email"].lower().strip()
        if not col.find_one({"email": email}):
            col.insert_one(
                {
                    "user_id": account["user_id"],
                    "email": email,
                    "full_name": account["full_name"],
                    "hashed_password": get_password_hash(account["password"]),
                    "role": account["role"],
                    "department": account["department"],
                    "is_active": True,
                    "created_at": utc_iso_now(),
                }
            )


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Retrieve a user record from MongoDB by normalized email address."""
    return get_users_col().find_one({"email": email.lower().strip()})


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve a user record from MongoDB by immutable user ID."""
    return get_users_col().find_one({"user_id": user_id})


def create_user(
    payload: UserCreate,
    created_by_user_id: Optional[str] = None,
) -> UserResponse:
    """Create a staff account and record the account-creation actor."""
    col = get_users_col()
    clean_email = payload.email.lower().strip()

    # Keep a service-level check as protection for callers that do not
    # construct the request through the Pydantic API schema.
    if payload.role not in ALLOWED_ROLES:
        raise ValueError("Invalid user role.")

    if col.find_one({"email": clean_email}):
        raise ValueError(f"User with email '{clean_email}' already exists.")

    assigned_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    now_iso = utc_iso_now()

    doc = {
        "user_id": assigned_id,
        "email": clean_email,
        "full_name": payload.full_name.strip(),
        "hashed_password": get_password_hash(payload.password),
        "role": payload.role,
        "department": payload.department.strip(),
        "is_active": True,
        "created_at": now_iso,
    }

    col.insert_one(doc)

    # Record both the newly created account and the authenticated actor.
    get_audit_events_col().insert_one(
        {
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "USER_CREATED",
            "user_id": assigned_id,
            "created_by_user_id": created_by_user_id,
            "user_role": doc["role"],
            "timestamp": now_iso,
            "details": (
                f"Registered user {doc['email']} with role {doc['role']}"
            ),
        }
    )

    return UserResponse(
        user_id=doc["user_id"],
        email=doc["email"],
        full_name=doc["full_name"],
        role=doc["role"],
        department=doc["department"],
        is_active=doc["is_active"],
        created_at=doc["created_at"],
    )


def authenticate_user(
    email: str,
    password: str,
) -> Optional[Dict[str, Any]]:
    """Verify credentials and reject inactive accounts."""
    user = get_user_by_email(email)
    if not user:
        return None

    if not verify_password(password, user["hashed_password"]):
        return None

    if not user.get("is_active", True):
        return None

    return user


def list_users(role: Optional[str] = None) -> List[UserResponse]:
    """List system users, optionally filtered by role."""
    col = get_users_col()
    query = {"role": role} if role else {}

    results: List[UserResponse] = []
    for doc in col.find(query):
        results.append(
            UserResponse(
                user_id=doc["user_id"],
                email=doc["email"],
                full_name=doc["full_name"],
                role=doc["role"],
                department=doc.get("department", "General Medicine"),
                is_active=doc.get("is_active", True),
                created_at=doc.get("created_at", utc_iso_now()),
            )
        )

    return results
