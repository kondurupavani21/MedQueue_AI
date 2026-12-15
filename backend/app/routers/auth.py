"""Staff and Doctor Authentication & Role-Based Authorization Router."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from app.core.security import create_access_token, decode_access_token
from app.schemas.auth import Token, UserCreate, UserLogin, UserResponse
from app.services.auth_service import (
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
    list_users,
)

router = APIRouter(prefix="/auth", tags=["Authentication & Access Control"])

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/token",
    auto_error=False,
)


def _to_user_response(user: dict) -> UserResponse:
    """Convert a stored user document into its public response model."""
    return UserResponse(
        user_id=user["user_id"],
        email=user["email"],
        full_name=user["full_name"],
        role=user["role"],
        department=user.get("department", "General Medicine"),
        is_active=user.get("is_active", True),
        created_at=user.get("created_at", ""),
    )


def get_current_user(
    token: str = Depends(oauth2_scheme),
) -> UserResponse:
    """Resolve the bearer token to an existing, active staff account."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Prefer the immutable user ID in the token. Email lookup is retained
    # for compatibility with any older tokens that do not contain user_id.
    user_id = payload.get("user_id")
    user = get_user_by_id(user_id) if user_id else get_user_by_email(payload["sub"])

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This user account is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _to_user_response(user)


def require_role(allowed_roles: List[str]):
    """Create a dependency that enforces the specified staff roles."""

    def role_checker(
        current_user: UserResponse = Depends(get_current_user),
    ) -> UserResponse:
        # Admin is the system-level role and may access role-restricted routes.
        if current_user.role not in allowed_roles and current_user.role != "Admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied: Role '{current_user.role}' lacks "
                    "permission for this operation."
                ),
            )
        return current_user

    return role_checker


# Role helper dependencies used by other routers.
require_doctor = require_role(["Doctor"])
require_receptionist = require_role(["Receptionist"])
require_admin = require_role(["Admin"])


@router.post(
    "/signup",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a staff account (Admin only)",
)
def signup(
    payload: UserCreate,
    current_user: UserResponse = Depends(require_admin),
) -> UserResponse:
    """Allow an authenticated administrator to provision a staff account."""
    try:
        return create_user(
            payload,
            created_by_user_id=current_user.user_id,
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        ) from val_err
    except Exception as exc:
        # Keep internal database or implementation details out of API responses.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Staff account creation failed.",
        ) from exc


def _create_token_response(user: dict) -> Token:
    """Create a JWT and public profile for an authenticated user."""
    access_token = create_access_token(
        subject=user["email"],
        claims={
            "role": user["role"],
            "user_id": user["user_id"],
            "name": user["full_name"],
        },
    )
    return Token(
        access_token=access_token,
        token_type="bearer",
        user=_to_user_response(user),
    )


@router.post(
    "/login",
    response_model=Token,
    summary="User login with JSON payload",
    description="Authenticates staff or clinician and returns a JWT access token.",
)
def login(payload: UserLogin) -> Token:
    """Authenticate staff using an email address and password."""
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _create_token_response(user)


@router.post(
    "/token",
    response_model=Token,
    summary="OAuth2 password-form login",
    description="OAuth2 form endpoint compatible with Swagger UI.",
)
def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
) -> Token:
    """Authenticate using the OAuth2 username/password form."""
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _create_token_response(user)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user profile",
)
def get_me(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    """Return the profile associated with the current bearer token."""
    return current_user


@router.post(
    "/logout",
    summary="User logout",
)
def logout() -> dict:
    """Acknowledge client-side logout for this stateless JWT setup."""
    return {
        "message": "Successfully logged out. Please clear client-side tokens."
    }


@router.get(
    "/users",
    response_model=List[UserResponse],
    summary="List staff users (Admin only)",
)
def get_users_list(
    current_user: UserResponse = Depends(require_admin),
) -> List[UserResponse]:
    """Allow administrators to inspect staff accounts."""
    return list_users()
