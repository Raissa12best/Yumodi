"""Gives or takes away admin rights. The person must have logged in to the app once. From the api folder:

    ..\\ai\\.venv\\Scripts\\python -m yumodi.grant 0781234567            make this person an admin
    ..\\ai\\.venv\\Scripts\\python -m yumodi.grant 0781234567 --remove   back to a normal account
    ..\\ai\\.venv\\Scripts\\python -m yumodi.grant --list                show the admins
"""
import sys

from fastapi import HTTPException
from sqlalchemy import select

from .account import clean_phone
from .db import SessionLocal, User, create_tables


def main(args: list[str]) -> int:
    create_tables()  # also brings an older database up to date
    with SessionLocal() as s:
        if args == ["--list"]:
            admins = s.scalars(select(User).where(User.role == "admin")).all()
            print("\n".join(f"{u.phone}  {u.name or '(no name)'}" for u in admins) or "No admins yet.")
            return 0
        if not args or len(args) > 2 or args[1:] not in ([], ["--remove"]):
            print(__doc__)
            return 2
        try:
            phone = clean_phone(args[0])
        except HTTPException as e:
            print(e.detail)
            return 1
        user = s.scalar(select(User).where(User.phone == phone))
        if not user:
            print(f"No account for {phone}. Log in to the app with this number once, then try again.")
            return 1
        user.role = "user" if args[1:] else "admin"
        s.commit()
        print(f"{phone} is now {'a normal account' if args[1:] else 'an admin'}.")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
