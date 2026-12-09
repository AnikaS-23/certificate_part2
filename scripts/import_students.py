"""Import verified student accounts into a CertiFlow SQLite database."""
import argparse
import csv
import re
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_COLUMNS = {
    "login_id",
    "full_name",
    "email",
    "department",
}
SEEDED_DEMO_EMAILS = {
    "1RV22CS041": ("student", "Aarav Shah", "aarav.shah@college.edu"),
    "HOD-CS-101": ("hod", "Prof. N. Rao", "n.rao@college.edu"),
    "PRINCIPAL-001": (
        "principal",
        "Dr. Kavita Menon",
        "principal@college.edu",
    ),
}


def valid_email(value):
    if value.count("@") != 1 or any(character.isspace() for character in value):
        return False
    local, domain = value.rsplit("@", 1)
    return bool(local and re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", domain))


def import_students(csv_path, database_path, restore_demo_emails=False):
    with open(csv_path, newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            raise ValueError(
                "CSV headers must include: "
                + ", ".join(sorted(REQUIRED_COLUMNS))
            )
        students = []
        seen_ids = set()
        for line_number, row in enumerate(reader, start=2):
            student = {
                key: (row.get(key) or "").strip()
                for key in REQUIRED_COLUMNS | {"programme"}
            }
            student["login_id"] = student["login_id"].upper()
            if not all(student[key] for key in REQUIRED_COLUMNS):
                raise ValueError(f"CSV line {line_number} has a missing required value")
            if not valid_email(student["email"]):
                raise ValueError(f"CSV line {line_number} has an invalid email address")
            if student["login_id"] in seen_ids:
                raise ValueError(f"CSV contains duplicate ID {student['login_id']}")
            seen_ids.add(student["login_id"])
            students.append(student)

    if not students:
        raise ValueError("CSV contains no student accounts")

    database_path = Path(database_path)
    if not database_path.is_file():
        raise FileNotFoundError(f"Database does not exist: {database_path}")

    db = sqlite3.connect(database_path)
    try:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE")
            if restore_demo_emails:
                for login_id, (role, full_name, email) in SEEDED_DEMO_EMAILS.items():
                    existing = db.execute(
                        "SELECT role, full_name FROM users WHERE login_id=?",
                        (login_id,),
                    ).fetchone()
                    if not existing:
                        continue
                    if (
                        existing["role"] != role
                        or existing["full_name"] != full_name
                    ):
                        raise ValueError(
                            f"Refusing to change non-demo account {login_id}"
                        )
                    email_owner = db.execute(
                        "SELECT login_id FROM users WHERE lower(email)=lower(?) "
                        "AND login_id<>?",
                        (email, login_id),
                    ).fetchone()
                    if email_owner:
                        raise ValueError(
                            f"Seed email for {login_id} belongs to another account"
                        )
                    db.execute(
                        "UPDATE users SET email=? WHERE login_id=?",
                        (email, login_id),
                    )

            for student in students:
                existing = db.execute(
                    "SELECT role FROM users WHERE login_id=?",
                    (student["login_id"],),
                ).fetchone()
                if existing and existing["role"] != "student":
                    raise ValueError(
                        f"ID {student['login_id']} is already assigned to a non-student role"
                    )
                duplicate_email = db.execute(
                    "SELECT login_id FROM users WHERE lower(email)=lower(?) "
                    "AND login_id<>?",
                    (student["email"], student["login_id"]),
                ).fetchone()
                if duplicate_email:
                    raise ValueError(
                        f"Email for {student['login_id']} is already assigned to another account"
                    )

                db.execute(
                    """
                    INSERT INTO users
                        (role, login_id, dob, full_name, email, department, programme)
                    VALUES ('student', ?, '', ?, ?, ?, ?)
                    ON CONFLICT(login_id) DO UPDATE SET
                        full_name=excluded.full_name,
                        email=excluded.email,
                        department=excluded.department,
                        programme=excluded.programme
                    """,
                    (
                        student["login_id"],
                        student["full_name"],
                        student["email"],
                        student["department"],
                        student["programme"] or None,
                    ),
                )
    finally:
        db.close()
    return len(students)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", help="CSV file with verified student accounts")
    parser.add_argument(
        "--database",
        default=str(ROOT / "data" / "certiflow.sqlite3"),
        help="Target CertiFlow SQLite database",
    )
    parser.add_argument(
        "--restore-demo-emails",
        action="store_true",
        help="Restore built-in example emails for matching seeded demo accounts",
    )
    args = parser.parse_args()
    imported = import_students(
        args.csv_file,
        args.database,
        restore_demo_emails=args.restore_demo_emails,
    )
    print(f"Imported or updated {imported} student account(s).")


if __name__ == "__main__":
    main()
