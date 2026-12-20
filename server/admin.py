"""Owner tools. Usage:
    python -m server.admin reset-password someone@example.com
    python -m server.admin verify someone@example.com
Works on whichever database your .env points to (SQLite file or DATABASE_URL)."""
import getpass
import sys

from dotenv import load_dotenv

load_dotenv()

from . import auth, db  # noqa: E402


def main(argv):
    if len(argv) != 3 or argv[1] not in ("reset-password", "verify"):
        print(__doc__)
        return 1
    db.init()
    email = argv[2].strip().lower()
    u = db.one("SELECT id FROM users WHERE email=?", (email,))
    if not u:
        print("No such user:", email)
        return 1
    if argv[1] == "verify":
        db.run("UPDATE users SET email_verified=1 WHERE id=?", (u["id"],))
        print("Email marked as verified.")
        return 0
    pw = getpass.getpass("New password (min 8 characters): ")
    if len(pw) < 8:
        print("Too short.")
        return 1
    db.run("UPDATE users SET pw_hash=? WHERE id=?", (auth.hash_pw(pw), u["id"]))
    print("Password updated. The user can log in now.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
