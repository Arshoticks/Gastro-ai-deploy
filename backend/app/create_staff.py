import argparse
import getpass

from sqlalchemy import func

from .auth import hash_password
from .database import Base, SessionLocal, engine
from .models import Account


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a staff login account.")
    parser.add_argument("--email", required=True, help="Staff email address")
    args = parser.parse_args()
    email = args.email.strip().lower()
    if "@" not in email or len(email) > 180:
        parser.error("Provide a valid email address.")

    password = getpass.getpass("Staff password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if len(password) < 12:
        parser.error("Password must contain at least 12 characters.")
    if password != confirmation:
        parser.error("Passwords do not match.")

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        existing = db.query(Account).filter(func.lower(Account.email) == email).first()
        if existing:
            parser.error("An account already exists for that email.")
        db.add(Account(email=email, password_hash=hash_password(password), role="staff"))
        db.commit()
    print("Staff account created.")


if __name__ == "__main__":
    main()
