from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, verify_password
from app.models.db_models import User
from app.models.schemas import LoginRequest, Token, UserOut
from app.audit.audit_service import log_event
from app.models.db_models import AuditEventType

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    normalized_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()

    # Identical error for "no such user" and "wrong password" so the
    # response can't be used to enumerate valid emails.
    if user is None or not verify_password(payload.password, user.hashed_password):
        log_event(
            db=db,
            event_type=AuditEventType.LOGIN_FAILURE,
            user=user,  # None if email not found, the User row if password was wrong
            details={"attempted_email": normalized_email, "reason": "invalid_credentials"},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")

    if not user.is_active:
        log_event(
            db=db,
            event_type=AuditEventType.LOGIN_FAILURE,
            user=user,
            details={"attempted_email": payload.email, "reason": "account_disabled"},
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    log_event(db=db, event_type=AuditEventType.LOGIN_SUCCESS, user=user, details={})

    return Token(access_token=create_access_token(user))


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user