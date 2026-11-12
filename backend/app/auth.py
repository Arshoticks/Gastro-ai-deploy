import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from .database import get_db
from .models import Account

AUTH_SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "")
if len(AUTH_SECRET_KEY) < 32:
    raise RuntimeError("AUTH_SECRET_KEY must contain at least 32 characters.")

COOKIE_NAME = "gasto_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
PASSWORD_HASHER = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return PASSWORD_HASHER.verify(password, password_hash)


def set_session_cookie(response: Response, account: Account) -> None:
    token = jwt.encode(
        {
            "sub": str(account.id),
            "exp": datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS),
        },
        AUTH_SECRET_KEY,
        algorithm="HS256",
    )
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=os.getenv("APP_ENV", "development").lower() == "production",
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, httponly=True, samesite="lax", path="/")


def get_current_account(
    request: Request,
    db: Session = Depends(get_db),
) -> Account:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        payload = jwt.decode(token, AUTH_SECRET_KEY, algorithms=["HS256"])
        subject = payload.get("sub")
        account_id = int(subject) if isinstance(subject, str) else 0
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Authentication required") from None

    account = db.query(Account).filter(Account.id == account_id, Account.is_active.is_(True)).first()
    if not account:
        raise HTTPException(status_code=401, detail="Authentication required")
    if account.role not in {"guest", "staff"}:
        raise HTTPException(status_code=403, detail="Account role is not permitted")
    return account


def require_staff(account: Account = Depends(get_current_account)) -> Account:
    if account.role != "staff":
        raise HTTPException(status_code=403, detail="Staff access required")
    return account


def require_customer_access(account: Account, customer_id: int) -> None:
    if account.role != "staff" and account.customer_id != customer_id:
        raise HTTPException(status_code=403, detail="Access to this customer profile is not allowed")
