import argparse
from app.database.session import SessionLocal, init_db
from app.models.models import User
from app.security import hash_password


def create_admin(email: str, username: str, full_name: str, password: str) -> None:
    init_db()
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email.lower()).first()
        if existing:
            existing.role = "admin"
            existing.is_active = True
            existing.password_hash = hash_password(password)
            db.commit()
            print(f"Updated existing user '{email}' to active admin.")
            return

        admin = User(
            email=email.lower(),
            username=username,
            full_name=full_name,
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"Created admin user '{email}'.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create or promote an admin user.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--full-name", default="System Administrator")
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    create_admin(args.email, args.username, args.full_name, args.password)
