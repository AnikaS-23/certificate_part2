"""Import the CertiFlow student and reviewer CSV rosters."""
import csv
import sqlite3
from pathlib import Path

from scripts.import_students import REQUIRED_COLUMNS as STUDENT_REQUIRED_COLUMNS
from scripts.import_students import valid_email


REVIEWER_REQUIRED_COLUMNS = {
    "login_id",
    "full_name",
    "email",
    "role",
    "designation",
}
REVIEWER_ROLES = {"hod", "principal", "office"}


def _read_roster(path, required_columns, optional_columns=()):
    with open(path, newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(line for line in source if line.strip())
        if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
            raise ValueError(
                f"{path} headers must include: "
                + ", ".join(sorted(required_columns))
            )

        accounts = []
        for line_number, row in enumerate(reader, start=2):
            account = {
                column: (row.get(column) or "").strip()
                for column in required_columns | set(optional_columns)
            }
            account["login_id"] = account["login_id"].upper()
            if not all(account[column] for column in required_columns):
                raise ValueError(
                    f"{path} line {line_number} has a missing required value"
                )
            if not valid_email(account["email"]):
                raise ValueError(
                    f"{path} line {line_number} has an invalid email address"
                )
            accounts.append(account)

    return accounts


def import_roster(student_path, reviewer_path, database_path):
    """Validate both rosters, then upsert them atomically into the user table."""
    students = _read_roster(
        student_path,
        STUDENT_REQUIRED_COLUMNS,
        optional_columns=("programme",),
    )
    reviewers = _read_roster(
        reviewer_path,
        REVIEWER_REQUIRED_COLUMNS,
        optional_columns=("department",),
    )

    seen_ids = set()
    seen_emails = set()
    for account in students:
        account["role"] = "student"
    for reviewer in reviewers:
        reviewer["role"] = reviewer["role"].lower()
        if reviewer["role"] not in REVIEWER_ROLES:
            raise ValueError(
                f"Reviewer {reviewer['login_id']} has unsupported role "
                f"{reviewer['role']!r}"
            )
        if reviewer["role"] == "hod" and not reviewer.get("department"):
            raise ValueError(
                f"HOD {reviewer['login_id']} must have a department"
            )

    for account in students + reviewers:
        if account["login_id"] in seen_ids:
            raise ValueError(f"CSV rosters contain duplicate ID {account['login_id']}")
        seen_ids.add(account["login_id"])
        email = account["email"].lower()
        if email in seen_emails:
            raise ValueError(f"CSV rosters contain duplicate email {email}")
        seen_emails.add(email)

    database_path = Path(database_path)
    if not database_path.is_file():
        raise FileNotFoundError(f"Database does not exist: {database_path}")

    db = sqlite3.connect(database_path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            for account in students + reviewers:
                existing = db.execute(
                    "SELECT role FROM users WHERE login_id=?",
                    (account["login_id"],),
                ).fetchone()
                if existing and existing["role"] != account["role"]:
                    raise ValueError(
                        f"ID {account['login_id']} is already assigned to "
                        f"the {existing['role']} role"
                    )

                email_owner = db.execute(
                    "SELECT login_id FROM users WHERE lower(email)=lower(?) "
                    "AND login_id<>?",
                    (account["email"], account["login_id"]),
                ).fetchone()
                if email_owner:
                    raise ValueError(
                        f"Email for {account['login_id']} is already assigned "
                        f"to {email_owner['login_id']}"
                    )

            for student in students:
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
                        student.get("programme") or None,
                    ),
                )

            for reviewer in reviewers:
                db.execute(
                    """
                    INSERT INTO users
                        (role, login_id, dob, full_name, email, department, designation)
                    VALUES (?, ?, '', ?, ?, ?, ?)
                    ON CONFLICT(login_id) DO UPDATE SET
                        full_name=excluded.full_name,
                        email=excluded.email,
                        department=excluded.department,
                        designation=excluded.designation
                    """,
                    (
                        reviewer["role"],
                        reviewer["login_id"],
                        reviewer["full_name"],
                        reviewer["email"],
                        reviewer.get("department") or None,
                        reviewer["designation"],
                    ),
                )
    finally:
        db.close()

    return {"students": len(students), "reviewers": len(reviewers)}
