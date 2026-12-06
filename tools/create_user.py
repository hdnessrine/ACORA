"""Create or update a user from the command line (production: ACORA_DEMO_MODE=false).
    python -m tools.create_user --username amira --name "Amira Ben Salem" --firm "Cabinet Atlas Conseil" --role accountant
The password is asked interactively (never put in shell history or the repository)."""
import argparse
import getpass

from sqlalchemy import select

from backend import auth
from database.database import init_db, session_scope
from database.models import Firm, User


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--firm", required=True)
    ap.add_argument("--email", required=True, help="the accountant's mailbox (receives the password-reset code)")
    ap.add_argument("--role", choices=["accountant"], default="accountant")
    a = ap.parse_args()
    pw = getpass.getpass("Password: ")
    if pw != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords differ.")
    init_db()
    with session_scope() as s:
        firm = s.scalars(select(Firm).where(Firm.name == a.firm)).first() or Firm(name=a.firm)
        s.add(firm); s.flush()
        user = s.scalars(select(User).where(User.username == a.username.lower())).first()
        if user is None:
            user = User(firm_id=firm.id, name=a.name, role=a.role, username=a.username.lower())
            s.add(user); s.flush()
        user.email = a.email.strip().lower()
        auth.set_password(s, user, pw)
    print("User saved.")


if __name__ == "__main__":
    main()
