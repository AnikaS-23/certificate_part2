"""CertiFlow MVP API — local demo implementation of the approved PRD."""
from __future__ import annotations
import hashlib, io, json, os, secrets, socket, sqlite3, time, smtplib
import logging
from contextlib import contextmanager
from email.message import EmailMessage
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4


import qrcode
from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from verification.integrity import calculate_pdf_hash
from dotenv import load_dotenv
from scripts.import_roster import import_roster

load_dotenv()

ROOT = Path(__file__).parent
DATA_DIR, CERT_DIR = ROOT / "data", ROOT / "generated_certificates"
DATA_DIR.mkdir(exist_ok=True); CERT_DIR.mkdir(exist_ok=True)
REQUEST_DOC_DIR = ROOT.parent / f"{ROOT.name}_private" / "request_documents"
REQUEST_DOC_DIR.mkdir(parents=True, exist_ok=True)
DB = DATA_DIR / "certiflow.sqlite3"
MAX_REQUEST_DOCUMENTS = 5
MAX_REQUEST_DOCUMENT_SIZE = 10 * 1024 * 1024
DEMO_MODE = os.getenv("CERTIFLOW_DEMO_MODE", "true").lower() == "true"
TEST_MODE = os.getenv("CERTIFLOW_TEST_MODE", "false").lower() == "true"
GMAIL_ADDRESS = os.getenv("CERTIFLOW_GMAIL", "").strip()
GMAIL_APP_PASSWORD = "".join(
    os.getenv("CERTIFLOW_GMAIL_APP_PASSWORD", "").split()

)
print("GMAIL ADDRESS LOADED:", bool(GMAIL_ADDRESS))
print("APP PASSWORD LOADED:", bool(GMAIL_APP_PASSWORD))
logger = logging.getLogger(__name__)
app = FastAPI(title="CertiFlow API", version="1.0.0")
DEMO_LOGIN_IDS = {
    "hod": "HOD-CS-101",
    "principal": "PRINCIPAL-001",
    "office": "OFFICE-001",
}
def send_otp_email(recipient: str, code: str):
    if DEMO_MODE:
        print(f"[DEMO MODE] OTP for {recipient}: {code}")
        return

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        raise HTTPException(
            500,
            "Gmail configuration is missing. Set CERTIFLOW_GMAIL and "
            "CERTIFLOW_GMAIL_APP_PASSWORD in .env, then restart the backend."
        )

    message = EmailMessage()
    message["Subject"] = "CertiFlow - Login Verification Code"
    message["From"] = GMAIL_ADDRESS
    message["To"] = recipient

    message.set_content(f"""
Hello,

Your CertiFlow login verification code is: {code}

This code expires in 2 minutes.

If you did not request this code, please ignore this email.

CertiFlow Team
""")

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        logger.warning(
            "Gmail rejected OTP authentication (SMTP %s).",
            error.smtp_code,
        )
        raise HTTPException(
            502,
            "Gmail rejected the configured login. Check that CERTIFLOW_GMAIL "
            "is the full Gmail address and CERTIFLOW_GMAIL_APP_PASSWORD is a "
            "Google app password. App passwords require 2-Step Verification."
        ) from error
    except smtplib.SMTPRecipientsRefused:
        logger.warning("Gmail rejected the OTP recipient address.")
        raise HTTPException(
            502,
            "Gmail rejected the recipient address. Check the email address "
            "registered for this account."
        ) from error
    except (
        smtplib.SMTPConnectError,
        smtplib.SMTPServerDisconnected,
        socket.timeout,
        OSError,
    ) as error:
        logger.warning(
            "Could not connect to Gmail SMTP (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            503,
            "Could not connect to Gmail SMTP on port 465. Check the internet "
            "connection and firewall, then restart the backend."
        ) from error
    except smtplib.SMTPException as error:
        logger.error(
            "Gmail rejected OTP delivery (SMTP %s).",
            getattr(error, "smtp_code", "unknown"),
        )
        raise HTTPException(
            502,
            "Gmail could not send the verification email. Check the Gmail "
            "settings and the backend log."
        ) from error

def send_notification_email(recipient: str, subject: str, body: str):
    """Send workflow notifications without interrupting the approval process."""

    if not recipient:
        print("[EMAIL] No recipient address. Notification skipped.")
        return False

    if DEMO_MODE:
        print("\n========== CERTIFLOW DEMO EMAIL ==========")
        print("To:", recipient)
        print("Subject:", subject)
        print(body)
        print("==========================================\n")
        return True

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        print("[EMAIL ERROR] Gmail configuration is missing.")
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = GMAIL_ADDRESS
    message["To"] = recipient
    message.set_content(body)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            server.send_message(message)

        print(f"[EMAIL] Notification sent to {recipient}")
        return True

    except smtplib.SMTPAuthenticationError as error:
        logger.error(
            "Gmail notification authentication failed (SMTP %s).",
            error.smtp_code,
        )
        return False
    except (smtplib.SMTPException, OSError, socket.timeout) as error:
        logger.error(
            "Gmail notification delivery failed (%s).",
            type(error).__name__,
        )
        return False

def now(): return datetime.now(timezone.utc)
def iso(): return now().isoformat()
@contextmanager
def conn():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
def rows(query, params=()):
    with conn() as db: return [dict(r) for r in db.execute(query, params).fetchall()]
def one(query, params=()):
    got = rows(query, params); return got[0] if got else None

def bootstrap():

    with conn() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, role TEXT NOT NULL, login_id TEXT UNIQUE NOT NULL, dob TEXT NOT NULL, full_name TEXT NOT NULL, email TEXT NOT NULL, department TEXT, programme TEXT, semester TEXT, academic_year TEXT, designation TEXT, recipient_email TEXT, login_email TEXT);
        CREATE TABLE IF NOT EXISTS otps (login_id TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, resend_after REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, student_id INTEGER NOT NULL, cert_type TEXT NOT NULL, purpose TEXT, company_name TEXT, start_date TEXT, end_date TEXT, domain_role TEXT, mobile_number TEXT, reason TEXT, additional_info TEXT, status TEXT NOT NULL, rejection_reason TEXT, assigned_hod_id INTEGER, hod_id INTEGER, principal_id INTEGER, office_id INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS request_documents (id TEXT PRIMARY KEY, request_id TEXT NOT NULL, original_name TEXT NOT NULL, storage_name TEXT NOT NULL, content_type TEXT NOT NULL, size_bytes INTEGER NOT NULL, uploaded_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS certificates (cert_id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, student_id INTEGER NOT NULL, status TEXT NOT NULL, sha256_hash TEXT NOT NULL, issued_at TEXT NOT NULL, signed_by TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit_logs (id INTEGER PRIMARY KEY, request_id TEXT, actor_id INTEGER, action TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_requests_student_created
            ON requests(student_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_requests_assignee_status_created
            ON requests(assigned_hod_id, status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_requests_status_created
            ON requests(status, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_logs_request
            ON audit_logs(request_id, id);
        CREATE INDEX IF NOT EXISTS idx_request_documents_request
            ON request_documents(request_id, uploaded_at, id);
        """)
        request_columns = [row["name"] for row in db.execute(
            "PRAGMA table_info(requests)"
        ).fetchall()]
        for column in ("mobile_number", "reason", "additional_info"):
            if column not in request_columns:
                db.execute(f"ALTER TABLE requests ADD COLUMN {column} TEXT")
        if "office_id" not in request_columns:
            db.execute("ALTER TABLE requests ADD COLUMN office_id INTEGER")

        otp_columns = [row["name"] for row in db.execute(
            "PRAGMA table_info(otps)"
        ).fetchall()]

        if "recipient_email" not in otp_columns:
            db.execute("ALTER TABLE otps ADD COLUMN recipient_email TEXT")


        session_columns = [row["name"] for row in db.execute(
            "PRAGMA table_info(sessions)"
        ).fetchall()]

        if "login_email" not in session_columns:
            db.execute("ALTER TABLE sessions ADD COLUMN login_email TEXT")
        # Add PDF integrity hash column if it doesn't exist(Anika)
        columns = [row["name"] for row in db.execute(
            "PRAGMA table_info(certificates)"
        ).fetchall()]

        if "pdf_sha256_hash" not in columns:
            db.execute(
                "ALTER TABLE certificates ADD COLUMN pdf_sha256_hash TEXT"
            )
        if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            db.executemany("INSERT INTO users(role,login_id,dob,full_name,email,department,programme,semester,academic_year,designation) VALUES(?,?,?,?,?,?,?,?,?,?)", [
              ("student","1RV22CS041","2004-08-15","Aarav Shah","aarav.shah@college.edu","Computer Science","B.E. Computer Science","7","2026–27","Student"),
              ("student","1RV22CS022","2004-04-18","Meera Nair","meera.nair@college.edu","Computer Science","B.E. Computer Science","7","2026–27","Student"),
              ("hod","HOD-CS-101","1978-03-11","Prof. N. Rao","n.rao@college.edu","Computer Science",None,None,None,"Head of Department"),
              ("principal","PRINCIPAL-001","1969-09-22","Dr. Kavita Menon","principal@college.edu",None,None,None,None,"Principal"),
              ("office","OFFICE-001","1980-01-01","CertiFlow Office","office@college.edu",None,None,None,None,"Certificate Office"),
            ])
        elif DEMO_MODE and not db.execute(
            "SELECT 1 FROM users WHERE role='office' LIMIT 1"
        ).fetchone():
            db.execute(
                "INSERT INTO users(role,login_id,dob,full_name,email,designation) "
                "VALUES(?,?,?,?,?,?)",
                ("office", "OFFICE-001", "1980-01-01", "CertiFlow Office",
                 "office@college.edu", "Certificate Office"),
            )
bootstrap()

def provision_configured_student():
    """Create/update one student from private Render environment variables."""
    login_id = os.getenv("CERTIFLOW_BOOTSTRAP_STUDENT_ID", "").strip().upper()
    full_name = os.getenv("CERTIFLOW_BOOTSTRAP_STUDENT_NAME", "").strip()
    email = os.getenv("CERTIFLOW_BOOTSTRAP_STUDENT_EMAIL", "").strip()
    department = os.getenv("CERTIFLOW_BOOTSTRAP_STUDENT_DEPARTMENT", "").strip()
    programme = os.getenv("CERTIFLOW_BOOTSTRAP_STUDENT_PROGRAMME", "").strip()

    # Do nothing unless all required values are configured.
    if not all((login_id, full_name, email, department)):
        return

    # Restore original example emails only for matching seeded demo accounts.
    if os.getenv("CERTIFLOW_RESTORE_DEMO_EMAILS", "false").lower() == "true":
        demo_accounts = {
            "1RV22CS041": ("student", "Aarav Shah", "aarav.shah@college.edu"),
            "HOD-CS-101": ("hod", "Prof. N. Rao", "n.rao@college.edu"),
            "PRINCIPAL-001": (
                "principal", "Dr. Kavita Menon", "principal@college.edu"
            ),
        }
        with conn() as db:
            for demo_id, (role, name, demo_email) in demo_accounts.items():
                existing = db.execute(
                    "SELECT role, full_name FROM users WHERE login_id=?",
                    (demo_id,),
                ).fetchone()
                if not existing:
                    continue
                if existing["role"] != role or existing["full_name"] != name:
                    raise RuntimeError(
                        f"Refusing to change non-demo account {demo_id}"
                    )
                owner = db.execute(
                    "SELECT login_id FROM users "
                    "WHERE lower(email)=lower(?) AND login_id<>?",
                    (demo_email, demo_id),
                ).fetchone()
                if owner:
                    raise RuntimeError(
                        f"Demo email is assigned to another account: {demo_id}"
                    )
                db.execute(
                    "UPDATE users SET email=? WHERE login_id=?",
                    (demo_email, demo_id),
                )

    with conn() as db:
        existing = db.execute(
            "SELECT role FROM users WHERE login_id=?", (login_id,)
        ).fetchone()

        if existing and existing["role"] != "student":
            raise RuntimeError("Configured ID belongs to a non-student account")

        owner = db.execute(
            "SELECT login_id FROM users "
            "WHERE lower(email)=lower(?) AND login_id<>?",
            (email, login_id),
        ).fetchone()
        if owner:
            raise RuntimeError("Configured email belongs to another account")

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
            (login_id, full_name, email, department, programme or None),
        )


def roster_path_from_env(variable, default_path):
    configured_path = os.getenv(variable, "").strip()
    return Path(configured_path).expanduser() if configured_path else default_path


STUDENT_ROSTER = roster_path_from_env(
    "CERTIFLOW_STUDENTS_CSV",
    ROOT / "students.csv",
)
REVIEWER_ROSTER = roster_path_from_env(
    "CERTIFLOW_REVIEWERS_CSV",
    ROOT / "reviewers.csv",
)

for variable, roster_path in (
    ("CERTIFLOW_STUDENTS_CSV", STUDENT_ROSTER),
    ("CERTIFLOW_REVIEWERS_CSV", REVIEWER_ROSTER),
):
    if os.getenv(variable, "").strip() and not roster_path.is_file():
        raise RuntimeError(f"{variable} points to a missing roster file")

if STUDENT_ROSTER.is_file() != REVIEWER_ROSTER.is_file():
    raise RuntimeError(
        "Both students.csv and reviewers.csv must be present to import the roster"
    )
if STUDENT_ROSTER.is_file():
    imported_roster = import_roster(STUDENT_ROSTER, REVIEWER_ROSTER, DB)
    logger.info(
        "Imported %s student and %s reviewer accounts from CSV",
        imported_roster["students"],
        imported_roster["reviewers"],
    )

provision_configured_student()


def notification_email_for(user):
    if TEST_MODE:
        session = one(
            """
            SELECT login_email
            FROM sessions
            WHERE user_id = ? AND expires_at > ?
            AND login_email IS NOT NULL
            ORDER BY expires_at DESC
            LIMIT 1
            """,
            (user["id"], time.time())
        )

        if session and session["login_email"]:
            return session["login_email"]

    return user["email"]

def public_base_url():
    configured = os.getenv("CERTIFLOW_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return configured

    port = os.getenv("CERTIFLOW_PORT", "8000")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            host_ip = probe.getsockname()[0]
    except OSError:
        try:
            host_ip = next(
                (
                    address[4][0]
                    for address in socket.getaddrinfo(
                        socket.gethostname(), None, socket.AF_INET
                    )
                    if not address[4][0].startswith("127.")
                ),
                "127.0.0.1",
            )
        except OSError:
            host_ip = "127.0.0.1"

    return f"http://{host_ip}:{port}"

class OtpStart(BaseModel):
    role: Literal["student", "executive"] | None = None
    login_id: str
    email: str
class OtpVerify(BaseModel): login_id: str; code: str
class RequestIn(BaseModel):
    cert_type: Literal["bonafide", "internship"]
    purpose: str | None = Field(default=None, max_length=300)
    company_name: str | None = Field(default=None, max_length=200)
    start_date: str | None = None
    end_date: str | None = None
    domain_role: str | None = Field(default=None, max_length=200)
    mobile_number: str | None = Field(default=None, max_length=40)
    reason: str | None = Field(default=None, max_length=1000)
    additional_info: str | None = Field(default=None, max_length=3000)
class DecisionIn(BaseModel): request_id: str; action: Literal["accept","forward","reject","final_approve","revoke"]; reason: str | None = Field(default=None, max_length=500)

def current_user(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Not authenticated")

    token = authorization.split(" ", 1)[1]

    session = one(
        "SELECT * FROM sessions WHERE token=? AND expires_at>?",
        (token, time.time())
    )

    if not session:
        raise HTTPException(401, "Session expired")

    user = one(
        "SELECT * FROM users WHERE id=?",
        (session["user_id"],)
    )

    if not user:
        raise HTTPException(401, "User not found")

    user["email"] = session["login_email"] or user["email"]

    return user

def audit(request_id, actor, action, note=None):
    with conn() as db: db.execute("INSERT INTO audit_logs(request_id,actor_id,action,note,created_at) VALUES(?,?,?,?,?)", (request_id, actor, action, note, iso()))
def public_user(user): return {k:user[k] for k in ("id","role","login_id","full_name","email","department","programme","semester","academic_year","designation")}
def require(user, *roles):
    if user["role"] not in roles: raise HTTPException(403, "This account cannot perform that action")

@app.post("/api/auth/request-otp")
def request_otp(payload: OtpStart):

    login_id = payload.login_id.strip().upper()
    entered_email = payload.email.strip().lower()

    user = one(
        "SELECT * FROM users WHERE login_id=?",
        (login_id,)
    )

    if not user:
        raise HTTPException(
            401,
            "No institutional account found for this ID"
        )

    if payload.role is not None and (
        (payload.role == "student") != (user["role"] == "student")
    ):
        raise HTTPException(
            401,
            "Account does not match the selected role"
        )

    if not entered_email:
        raise HTTPException(422, "Enter your registered email address")

    if (
        "@" not in entered_email
        or "." not in entered_email.split("@")[-1]
        or len(entered_email) > 254
    ):
        raise HTTPException(422, "Enter a valid email address")

    registered_email = (user["email"] or "").strip().lower()

    if TEST_MODE:
        recipient = entered_email
    else:
        email_accounts = one(
            "SELECT count(*) AS total FROM users WHERE lower(email)=?",
            (registered_email,),
        )["total"]
        if email_accounts != 1:
            raise HTTPException(
                409,
                "This registered email is assigned to multiple accounts. "
                "Contact the administrator to correct the account records.",
            )
        if entered_email != registered_email:
            raise HTTPException(
                401,
                "Use your institution-registered email"
            )
        recipient = registered_email

    prior = one(
        "SELECT * FROM otps WHERE login_id=?",
        (login_id,)
    )

    if prior and prior["resend_after"] > time.time():
        raise HTTPException(
            429,
            f"Try again in {int(prior['resend_after'] - time.time())} seconds"
        )

    code = f"{secrets.randbelow(1_000_000):06d}"

    with conn() as db:
        db.execute("""
            INSERT OR REPLACE INTO otps
            (login_id, code_hash, expires_at, attempts, resend_after, recipient_email)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            login_id,
            hashlib.sha256(code.encode()).hexdigest(),
            time.time() + 120,
            0,
            time.time() + 30,
            recipient
        ))

    try:
        send_otp_email(recipient, code)
    except HTTPException:
        with conn() as db:
            db.execute("DELETE FROM otps WHERE login_id=?", (login_id,))
        raise

    email_hint = recipient[:2] + "•••@" + recipient.split("@", 1)[1]
    response = {
        "message": "Verification code sent",
        "expires_in": 120,
        "resend_in": 30,
        "email_hint": email_hint
    }

    if DEMO_MODE:
        response["dev_otp"] = code

    return response

@app.post("/api/auth/student-login") #added by Anika
def student_login():
    raise HTTPException(
        410,
        "Date-of-birth login has been retired. Use institutional email OTP.",
    )

@app.post("/api/auth/verify-otp")
def verify_otp(payload: OtpVerify):
    otp = one("SELECT * FROM otps WHERE login_id=?", (payload.login_id.strip().upper(),))
    if not otp or otp["expires_at"] < time.time(): raise HTTPException(401, "That code has expired")
    if otp["attempts"] >= 3: raise HTTPException(429, "Too many attempts. Request a new code.")
    if otp["code_hash"] != hashlib.sha256(payload.code.encode()).hexdigest():
        with conn() as db: db.execute("UPDATE otps SET attempts=attempts+1 WHERE login_id=?", (payload.login_id.strip().upper(),))
        raise HTTPException(401, "Incorrect code")
    user = one("SELECT * FROM users WHERE login_id=?", (payload.login_id.strip().upper(),)); token = secrets.token_urlsafe(32)
    with conn() as db:
        db.execute("DELETE FROM otps WHERE login_id=?", (user["login_id"],)); db.execute("INSERT INTO sessions(token,user_id,expires_at,login_email) VALUES(?,?,?,?)", (token,user["id"],time.time()+8*3600,otp["recipient_email"]))
    return {"token":token,"user":public_user(user)}

@app.post("/api/auth/demo-login")
def demo_login(role: Literal["student", "hod", "principal", "office"]):
    """Issue a demo session only for the explicitly seeded staff demo accounts."""
    if not DEMO_MODE:
        raise HTTPException(403, "Demo login is disabled")
    login_id = DEMO_LOGIN_IDS.get(role)
    if not login_id:
        raise HTTPException(403, "Demo login is available only for staff demo accounts")
    user = one(
        "SELECT * FROM users WHERE role=? AND login_id=?",
        (role, login_id),
    )
    if not user:
        raise HTTPException(404, "The configured staff demo account is unavailable")
    token = secrets.token_urlsafe(32)
    with conn() as db: db.execute("INSERT INTO sessions(token,user_id,expires_at,login_email) VALUES(?,?,?,?)", (token,user["id"],time.time()+8*3600,user["email"]))
    return {"token":token,"user":public_user(user),"demo":True}

@app.get("/api/me")
def me(user=Depends(current_user)): return public_user(user)

def find_department_hod_id(department: str | None) -> int | None:
    if not department:
        return None
    hods = rows("SELECT id FROM users WHERE role='hod' AND department=? ORDER BY id ASC", (department,))
    if len(hods) != 1:
        return None
    return hods[0]["id"]

def hod_can_access_request(user, r, student=None) -> bool:
    if user["role"] != "hod":
        return True
    if student is None:
        student = one("SELECT department FROM users WHERE id=?", (r["student_id"],))
    if not user["department"] or not student or student["department"] != user["department"]:
        return False
    if r["assigned_hod_id"] is not None:
        return r["assigned_hod_id"] == user["id"]
    return find_department_hod_id(user["department"]) == user["id"]

def can_view_request(user, request_record) -> bool:
    if user["role"] == "student":
        return request_record["student_id"] == user["id"]
    if user["role"] == "hod":
        return hod_can_access_request(user, request_record)
    if user["role"] == "principal":
        return (
            request_record["cert_type"] == "bonafide"
            and (
                request_record["status"] == "principal_review"
                or (
                    request_record["status"] in ("approved", "rejected")
                    and request_record["principal_id"] is not None
                )
            )
        )
    if user["role"] == "office":
        return (
            request_record["cert_type"] == "internship"
            and (
                request_record["status"] == "office_review"
                or (
                    request_record["status"] in ("approved", "rejected")
                    and request_record["office_id"] is not None
                )
            )
        )
    return False

async def prepare_request_documents(files):
    if len(files) > MAX_REQUEST_DOCUMENTS:
        raise HTTPException(
            422,
            f"Upload no more than {MAX_REQUEST_DOCUMENTS} supporting documents"
        )

    allowed_signatures = {
        ".pdf": (b"%PDF-", "application/pdf"),
        ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
        ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
        ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    }
    prepared = []
    try:
        for upload in files:
            filename = Path((upload.filename or "").replace("\\", "/")).name
            extension = Path(filename).suffix.lower()
            signature = allowed_signatures.get(extension)
            if not filename or len(filename) > 255 or not signature:
                raise HTTPException(
                    422,
                    "Supporting documents must have a valid name and be PDF, PNG, or JPEG files"
                )

            content = await upload.read(MAX_REQUEST_DOCUMENT_SIZE + 1)
            if not content:
                raise HTTPException(422, f"{filename} is empty")
            if len(content) > MAX_REQUEST_DOCUMENT_SIZE:
                raise HTTPException(
                    413,
                    f"{filename} exceeds the 10 MB per-file limit"
                )
            if not content.startswith(signature[0]):
                raise HTTPException(
                    422,
                    f"{filename} does not match its file type"
                )

            prepared.append({
                "original_name": filename,
                "extension": extension,
                "content_type": signature[1],
                "content": content,
            })
    finally:
        for upload in files:
            await upload.close()
    return prepared

def store_request_documents(request_id, actor_id, documents):
    stored_paths = []
    document_rows = []
    try:
        for document in documents:
            document_id = uuid4().hex
            storage_name = f"{uuid4().hex}{document['extension']}"
            path = REQUEST_DOC_DIR / storage_name
            path.write_bytes(document["content"])
            stored_paths.append(path)
            document_rows.append((
                document_id,
                request_id,
                document["original_name"],
                storage_name,
                document["content_type"],
                len(document["content"]),
                iso(),
            ))

        with conn() as db:
            db.executemany(
                """
                INSERT INTO request_documents
                (id, request_id, original_name, storage_name, content_type, size_bytes, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                document_rows,
            )
            db.executemany(
                """
                INSERT INTO audit_logs(request_id, actor_id, action, note, created_at)
                VALUES (?, ?, 'document_uploaded', ?, ?)
                """,
                [
                    (request_id, actor_id, row[2], iso())
                    for row in document_rows
                ],
            )
    except Exception:
        for path in stored_paths:
            if path.exists():
                path.unlink()
        raise

@app.post("/api/requests")
async def create_request(request: Request, user=Depends(current_user)):
    require(user,"student")
    uploaded_files = []
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        form = await request.form(max_files=MAX_REQUEST_DOCUMENTS, max_fields=20)
        payload_data = {
            field: form.get(field)
            for field in RequestIn.model_fields
        }
        uploaded_files = [
            item
            for item in form.getlist("documents")
            if getattr(item, "filename", "")
        ]
    else:
        try:
            payload_data = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise HTTPException(
                422,
                "Request must be JSON or a multipart form"
            ) from error
        if not isinstance(payload_data, dict):
            raise HTTPException(422, "Request body must be an object")

    documents = await prepare_request_documents(uploaded_files)
    try:
        payload = RequestIn(**payload_data)
    except ValidationError as error:
        raise HTTPException(422, error.errors()) from error

    if payload.cert_type == "bonafide" and not payload.purpose: raise HTTPException(422,"Choose a certificate purpose")
    if payload.cert_type == "internship" and not all([payload.company_name,payload.start_date,payload.end_date,payload.domain_role]): raise HTTPException(422,"Complete all internship fields")
    request_id = f"REQ-{now().year}-{secrets.token_hex(3).upper()}"
    assigned_hod_id = find_department_hod_id(user["department"])
    if assigned_hod_id is None:
        raise HTTPException(
            409,
            "A unique HOD must be configured for your department before submitting requests",
        )
    with conn() as db:
        db.execute(
            """
            INSERT INTO requests
            (id, student_id, cert_type, purpose, company_name, start_date, end_date,
             domain_role, mobile_number, reason, additional_info, status,
             assigned_hod_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                user["id"],
                payload.cert_type,
                payload.purpose,
                payload.company_name,
                payload.start_date,
                payload.end_date,
                payload.domain_role,
                payload.mobile_number,
                payload.reason.strip() if payload.reason else None,
                payload.additional_info.strip() if payload.additional_info else None,
                "hod_review",
                assigned_hod_id,
                iso(),
                iso(),
            ),
        )
    try:
        audit(request_id,user["id"],"submitted")
        store_request_documents(request_id, user["id"], documents)
    except Exception:
        with conn() as db:
            db.execute("DELETE FROM audit_logs WHERE request_id=?", (request_id,))
            db.execute("DELETE FROM request_documents WHERE request_id=?", (request_id,))
            db.execute("DELETE FROM requests WHERE id=?", (request_id,))
        raise

    hod = one("SELECT * FROM users WHERE id=?", (assigned_hod_id,))

    if hod:
        hod_email = notification_email_for(hod)

        send_notification_email(
            hod_email,
            f"CertiFlow: New {payload.cert_type.title()} Request",
            f"""
    Hello {hod['full_name']},

    A new certificate request has been submitted.

    Request ID: {request_id}
    Student: {user['full_name']}
    USN: {user['login_id']}
    Certificate: {payload.cert_type.title()}

    Please log in to CertiFlow to review the request.

    CertiFlow - RNS Institute of Technology
    """
        )

    return {
        "request_id": request_id,
        "status": "hod_review",
        "message": "Request submitted to the HOD queue"
    }

@app.get("/api/requests/{request_id}/documents/{document_id}")
def download_request_document(
    request_id: str,
    document_id: str,
    user=Depends(current_user),
):
    request_record = one(
        "SELECT * FROM requests WHERE id=?",
        (request_id,)
    )
    if not request_record:
        raise HTTPException(404, "Request not found")
    if not can_view_request(user, request_record):
        raise HTTPException(403, "You are not authorized to view this request")

    document = one(
        """
        SELECT * FROM request_documents
        WHERE id=? AND request_id=?
        """,
        (document_id, request_id),
    )
    if not document:
        raise HTTPException(404, "Supporting document not found")

    path = REQUEST_DOC_DIR / document["storage_name"]
    if not path.is_file():
        raise HTTPException(404, "Supporting document is unavailable")
    return FileResponse(
        path,
        media_type=document["content_type"],
        filename=document["original_name"],
    )
def request_view(r):
    student=one("SELECT * FROM users WHERE id=?",(r["student_id"],)); cert=one("SELECT * FROM certificates WHERE request_id=?",(r["id"],))
    rejected_by_hod = r["status"] == "rejected" and r["hod_id"] is not None
    rejected_by_principal = r["status"] == "rejected" and r["principal_id"] is not None
    documents = rows(
        """
        SELECT id, original_name, content_type, size_bytes, uploaded_at
        FROM request_documents WHERE request_id=? ORDER BY uploaded_at, id
        """,
        (r["id"],),
    )
    history = rows(
        """
        SELECT a.action, a.note, a.created_at,
               u.full_name AS actor_name, u.role AS actor_role
        FROM audit_logs a
        LEFT JOIN users u ON u.id=a.actor_id
        WHERE a.request_id=?
        ORDER BY a.id
        """,
        (r["id"],),
    )
    return {
        **r,
        "student": public_user(student),
        "certificate": cert,
        "documents": documents,
        "history": history,
        "timeline": [
            {"key": "submitted", "label": "Submitted", "complete": True},
            {
                "key": "hod_review",
                "label": "HOD Review",
                "complete": r["status"] in (
                    "principal_review", "office_review", "approved"
                ) or rejected_by_hod or rejected_by_principal,
            },
            {
                "key": "office_review" if r["cert_type"] == "internship" else "principal_review",
                "label": "Office Review" if r["cert_type"] == "internship" else "Principal Review",
                "complete": r["status"] == "approved" or rejected_by_principal or (
                    r["status"] == "rejected" and r["office_id"] is not None
                ),
            },
            {
                "key": "approved",
                "label": "Issued",
                "complete": r["status"] == "approved",
            },
        ],
    }

@app.get("/api/requests/mine")
def mine(user=Depends(current_user)):
    require(user,"student"); return [request_view(r) for r in rows("SELECT * FROM requests WHERE student_id=? ORDER BY created_at DESC",(user["id"],))]

@app.get("/api/executive/queue")
def queue(status: str | None=None, user=Depends(current_user)):
    require(user, "hod", "principal", "office")
    wanted = {
        "hod": "hod_review",
        "principal": "principal_review",
        "office": "office_review",
    }[user["role"]]
    base_where = ""
    base_params: list = []
    if user["role"] == "hod":
        if not user["department"]:
            return {"summary":{"pending":0,"accepted":0,"total":0,"received":0,"approved":0,"rejected":0},"items":[]}
        assignment_filter = (
            "(r.assigned_hod_id IS NULL OR r.assigned_hod_id=?)"
            if find_department_hod_id(user["department"]) == user["id"]
            else "r.assigned_hod_id=?"
        )
        base_where = f"s.department=? AND {assignment_filter}"
        base_params = [user["department"], user["id"]]
    elif user["role"] == "principal":
        base_where = (
            "r.cert_type='bonafide' AND "
            "(r.status IN ('principal_review','approved') OR "
            "(r.status='rejected' AND r.principal_id IS NOT NULL))"
        )
    else:
        base_where = (
            "r.cert_type='internship' AND "
            "(r.status IN ('office_review','approved') OR "
            "(r.status='rejected' AND r.office_id IS NOT NULL))"
        )

    conditions = [base_where] if base_where else []
    params = list(base_params)
    if status == "accepted":
        conditions.append(
            "r.status IN ('principal_review','office_review','approved')"
        )
    elif status == "approved":
        conditions.append("r.status='approved'")
    elif status == "rejected":
        conditions.append("r.status='rejected'")
    elif status == "completed":
        conditions.append("r.status IN ('approved','rejected')")
    elif status == "history":
        if user["role"] == "hod":
            conditions.append(
                "(r.hod_id=? OR EXISTS ("
                "SELECT 1 FROM audit_logs a WHERE a.request_id=r.id "
                "AND a.actor_id=? AND a.action IN ('accept','forward','reject')))"
            )
            params.extend((user["id"], user["id"]))
        else:
            conditions.append(
                "r.status IN (?, 'approved', 'rejected')"
            )
            params.append(wanted)
    elif status != "total":
        conditions.append("r.status=?")
        params.append(wanted)

    where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    items=[request_view(r) for r in rows(f"SELECT r.* FROM requests r JOIN users s ON s.id=r.student_id{where_sql} ORDER BY r.created_at DESC",params)]

    scope_sql = (" WHERE " + base_where) if base_where else ""
    scope_and = (scope_sql + " AND ") if scope_sql else " WHERE "
    total=one(f"SELECT count(*) AS n FROM requests r JOIN users s ON s.id=r.student_id{scope_sql}", base_params)["n"]
    accepted=one(f"SELECT count(*) AS n FROM requests r JOIN users s ON s.id=r.student_id{scope_and}r.status IN ('principal_review','office_review','approved')", base_params)["n"]
    pending=one(f"SELECT count(*) AS n FROM requests r JOIN users s ON s.id=r.student_id{scope_and}r.status=?", [*base_params, wanted])["n"]
    approved=one(f"SELECT count(*) AS n FROM requests r JOIN users s ON s.id=r.student_id{scope_and}r.status='approved'", base_params)["n"]
    rejected=one(f"SELECT count(*) AS n FROM requests r JOIN users s ON s.id=r.student_id{scope_and}r.status='rejected'", base_params)["n"]
    return {"summary":{"pending":pending,"accepted":accepted,"total":total,"received":total,"approved":approved,"rejected":rejected},"items":items}

@app.get("/api/requests/{request_id}/preview")
def preview_request_certificate(request_id: str, user=Depends(current_user)):
    require(user, "hod", "principal", "office")
    request_record = one("SELECT * FROM requests WHERE id=?", (request_id,))
    if not request_record:
        raise HTTPException(404, "Request not found")
    if not can_view_request(user, request_record):
        raise HTTPException(403, "You are not authorized to preview this request")
    if request_record["status"] not in (
        "hod_review", "principal_review", "office_review"
    ):
        raise HTTPException(409, "Draft previews are only available during review")

    content = render_pdf("PREVIEW", request_id=request_id, preview=True)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="certificate-preview.pdf"',
            "Cache-Control": "no-store",
        },
    )

@app.post("/api/executive/decision")
def decision(payload: DecisionIn, user=Depends(current_user)):
    require(user, "hod", "principal", "office")
    r = one("SELECT * FROM requests WHERE id=?", (payload.request_id,))
    if not r:
        raise HTTPException(404, "Request not found")
    if user["role"] == "hod" and not hod_can_access_request(user, r):
        raise HTTPException(403, "You are not authorized to act on this request")
    review_status = {
        "hod": "hod_review",
        "principal": "principal_review",
        "office": "office_review",
    }[user["role"]]
    allowed_type = {
        "hod": r["cert_type"] in ("bonafide", "internship"),
        "principal": r["cert_type"] == "bonafide",
        "office": r["cert_type"] == "internship",
    }[user["role"]]
    if not allowed_type:
        raise HTTPException(403, "This authority cannot process that certificate type")
    if payload.action=="reject":
        if r["status"] != review_status:
            raise HTTPException(409,"That decision is not valid for this request state")
        if not payload.reason or len(payload.reason.strip())<3: raise HTTPException(422,"A concise rejection reason is required")
        new="rejected"
        if user["role"]=="hod":
            update="status=?,rejection_reason=?,hod_id=?,updated_at=?"
            values=(new,payload.reason.strip(),user["id"],iso(),r["id"])
        elif user["role"] == "principal":
            update="status=?,rejection_reason=?,principal_id=?,updated_at=?"
            values=(new,payload.reason.strip(),user["id"],iso(),r["id"])
        else:
            update="status=?,rejection_reason=?,office_id=?,updated_at=?"
            values=(new,payload.reason.strip(),user["id"],iso(),r["id"])
    elif user["role"] == "hod" and payload.action in ("accept", "forward") and r["status"] == "hod_review":
        new = "principal_review" if r["cert_type"] == "bonafide" else "office_review"
        update = "status=?,hod_id=?,updated_at=?"
        values = (new, user["id"], iso(), r["id"])
    elif user["role"] in ("principal", "office") and payload.action=="final_approve" and r["status"]==review_status:
        new = "approved"
        reviewer_column = "principal_id" if user["role"] == "principal" else "office_id"
        update = f"status=?,{reviewer_column}=?,updated_at=?"
        values = (new, user["id"], iso(), r["id"])
    elif user["role"] == "principal" and payload.action == "revoke" and r["status"] == "approved":
        with conn() as db:
            db.execute(
                "UPDATE certificates SET status='revoked' WHERE request_id=?",
                (r["id"],)
            )

        audit(r["id"], user["id"], "revoked", payload.reason)

        student = one(
            "SELECT * FROM users WHERE id=?",
            (r["student_id"],)
        )

        send_notification_email(
            notification_email_for(student),
            "CertiFlow: Certificate Revoked",
            f"""
Hello {student['full_name']},

Your previously issued certificate has been revoked.

Request ID: {r['id']}
Reason: {payload.reason or 'Please contact the institution for details.'}

Please contact the department if you need clarification.

CertiFlow - RNS Institute of Technology
"""
        )

        return {"status": "revoked", "message": "Certificate revoked"}
    else:
        raise HTTPException(409,"That decision is not valid for this request state")
    with conn() as db:
        cur = db.execute(
            f"UPDATE requests SET {update} WHERE id=? AND status=?",
            (*values, r["status"])
        )
        if cur.rowcount == 0:
            raise HTTPException(409, "That decision is not valid for this request state")

    audit(r["id"], user["id"], payload.action, payload.reason.strip() if payload.reason else None)

    student = one(
        "SELECT * FROM users WHERE id=?",
        (r["student_id"],)
    )

    certificate = None

    if new == "approved":
        issue_certificate(r["id"], user)
        certificate = one(
            "SELECT * FROM certificates WHERE request_id=?",
            (r["id"],)
        )

    if new in ("principal_review", "office_review"):
        authority_role = (
            "principal" if new == "principal_review" else "office"
        )
        authority = one(
            "SELECT * FROM users WHERE role=? ORDER BY id LIMIT 1",
            (authority_role,),
        )

        if authority:
            send_notification_email(
                notification_email_for(authority),
                "CertiFlow: Request Awaiting Your Approval",
                f"""
    Hello {authority['full_name']},

    A certificate request has been forwarded by the HOD.

    Request ID: {r['id']}
    Student: {student['full_name']}
    USN: {student['login_id']}
    Certificate: {r['cert_type'].title()}

    Please log in to CertiFlow for final review.

    CertiFlow - RNS Institute of Technology
    """
            )

    elif new == "approved":
        send_notification_email(
            notification_email_for(student),
            "CertiFlow: Your Certificate Has Been Approved",
            f"""
    Hello {student['full_name']},

    Good news! Your certificate request has been approved.

    Request ID: {r['id']}
    Certificate ID: {certificate['cert_id'] if certificate else 'See your dashboard'}

    You can now log in to CertiFlow and download your certificate PDF.

    You can also use the certificate's QR code to verify its authenticity.

    CertiFlow - RNS Institute of Technology
    """
        )

    elif new == "rejected":
        send_notification_email(
            notification_email_for(student),
            "CertiFlow: Update on Your Certificate Request",
            f"""
    Hello {student['full_name']},

    Your certificate request has been rejected.

    Request ID: {r['id']}
    Reason: {payload.reason}

    Please review the reason in your CertiFlow dashboard.

    CertiFlow - RNS Institute of Technology
    """
        )

    return {
        "status": new,
        "message": "Decision recorded"
}

def issue_certificate(request_id, signer):
    existing = one("SELECT * FROM certificates WHERE request_id=?", (request_id,))
    if existing:
        return existing
    r=one("SELECT * FROM requests WHERE id=?",(request_id,)); student=one("SELECT * FROM users WHERE id=?",(r["student_id"],))
    cert_id=f"{'BON' if r['cert_type']=='bonafide' else 'INT'}-{now().year}-{secrets.token_hex(3).upper()}"; issued=iso()
    digest=hashlib.sha256(f"{cert_id}|{student['login_id']}|{issued}|{r['cert_type']}|reserved-signature-assets-v1".encode()).hexdigest()
    with conn() as db: db.execute("INSERT INTO certificates(cert_id,request_id,student_id,status,sha256_hash,issued_at,signed_by) VALUES(?,?,?,?,?,?,?)",(cert_id,request_id,student["id"],"valid",digest,issued,signer["full_name"]))
    render_pdf(cert_id)

    # Calculate and store the actual PDF hash(Anika)
    pdf_path = CERT_DIR / f"{cert_id}.pdf"
    pdf_hash = calculate_pdf_hash(pdf_path)

    with conn() as db:
        db.execute(
            "UPDATE certificates SET pdf_sha256_hash=? WHERE cert_id=?",
            (pdf_hash, cert_id)
        )


def render_pdf(cert_id, request_id=None, preview=False):
    if preview:
        r = one("SELECT * FROM requests WHERE id=?", (request_id,))
        if not r:
            raise HTTPException(404, "Request not found")
        cert = {
            "cert_id": "PREVIEW",
            "issued_at": iso(),
            "signed_by": "Pending approval",
            "sha256_hash": None,
        }
        output = io.BytesIO()
    else:
        cert = one("SELECT * FROM certificates WHERE cert_id=?", (cert_id,))
        r = one("SELECT * FROM requests WHERE id=?", (cert["request_id"],))
        output = str(CERT_DIR / f"{cert_id}.pdf")
    student = one("SELECT * FROM users WHERE id=?", (r["student_id"],))

    c = canvas.Canvas(output, pagesize=A4)
    w, h = A4

    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_JUSTIFY
    from reportlab.lib.utils import ImageReader
    from xml.sax.saxutils import escape

    # Institute heading
    c.setFillColor(colors.black)
    c.setFont("Times-Bold", 17)
    c.drawCentredString(
        w/2, h-24*mm,
        "CERTIFLOW INSTITUTE OF TECHNOLOGY"
    )

    c.setFont("Times-Roman", 10)
    c.drawCentredString(
        w/2, h-34*mm,
        "Affiliated to a State University · Bengaluru, Karnataka"
    )

    # Horizontal line
    c.setLineWidth(0.8)
    c.line(13*mm, h-42*mm, w-13*mm, h-42*mm)

    # Reference and date
    c.setFont("Times-Roman", 11)
    c.drawString(
        13*mm,
        h-56*mm,
        "Ref: DRAFT - NOT ISSUED" if preview else f"Ref: {cert_id}",
    )
    c.drawRightString(
        w-13*mm, h-56*mm,
        "Date: At issuance" if preview else f"Date: {cert['issued_at'][:10]}"
    )

    # Certificate heading
    title = (
        "BONAFIDE CERTIFICATE"
        if r["cert_type"] == "bonafide"
        else "INTERNSHIP PERMISSION LETTER"
    )

    c.setFont("Times-Bold", 14)
    c.drawCentredString(w/2, h-73*mm, title)

    title_width = c.stringWidth(title, "Times-Bold", 14)
    c.setLineWidth(0.7)
    c.line(
        (w-title_width)/2, h-74*mm,
        (w+title_width)/2, h-74*mm
    )

    student_identity = (
        f"<b>{escape(student['full_name'])}</b>, bearing USN "
        f"<b>{escape(student['login_id'])}</b>, is enrolled in "
        f"<b>{escape(student['programme'] or 'the institution')}</b> "
        f"within the Department of "
        f"<b>{escape(student['department'] or 'the institution')}</b>"
    )
    if student["semester"]:
        student_identity += f", Semester <b>{escape(str(student['semester']))}</b>"
    if student["academic_year"]:
        student_identity += (
            f", for the academic year "
            f"<b>{escape(str(student['academic_year']))}</b>"
        )

    if r["cert_type"] == "bonafide":
        purpose_clause = (
            f" This certificate is issued at the student's request for "
            f"<b>{escape(r['purpose'])}</b>."
            if r["purpose"]
            else ""
        )
        body = (
            f"This is to certify that {student_identity}."
            f"<br/><br/>"
            f"This certificate confirms the student's enrolment with the "
            f"institution and is issued for official use."
            f"{purpose_clause}"
        )
    else:
        company = escape(r["company_name"] or "the stated organisation")
        role = escape(r["domain_role"] or "the stated role")
        schedule = ""
        if r["start_date"] and r["end_date"]:
            schedule = (
                f" from <b>{escape(r['start_date'])}</b> to "
                f"<b>{escape(r['end_date'])}</b>"
            )
        use_clause = (
            f" This letter is issued for submission to "
            f"<b>{escape(r['purpose'])}</b>."
            if r["purpose"]
            else ""
        )
        body = (
            f"To whom it may concern:"
            f"<br/><br/>"
            f"This letter confirms that {student_identity} and is granted "
            f"institutional permission to undertake internship training "
            f"with <b>{company}</b> as <b>{role}</b>{schedule}, subject to "
            f"the institution's academic policies."
            f"{use_clause}"
        )

    style = ParagraphStyle(
        "CertificateText",
        fontName="Times-Roman",
        fontSize=12,
        leading=21,
        alignment=TA_JUSTIFY
    )

    paragraph = Paragraph(body, style)
    paragraph.wrapOn(c, w-26*mm, 95*mm)
    paragraph.drawOn(c, 13*mm, h-165*mm)

    approval = one(
        """
        SELECT h.full_name AS hod_name, h.designation AS hod_designation,
               p.full_name AS principal_name,
               p.designation AS principal_designation,
               o.full_name AS office_name,
               o.designation AS office_designation
        FROM requests r
        LEFT JOIN users h ON h.id=r.hod_id
        LEFT JOIN users p ON p.id=r.principal_id
        LEFT JOIN users o ON o.id=r.office_id
        WHERE r.id=?
        """,
        (r["id"],),
    ) or {}
    approval_dates = rows(
        """
        SELECT action, created_at FROM audit_logs
        WHERE request_id=? AND action IN ('accept', 'forward', 'final_approve')
        ORDER BY id
        """,
        (r["id"],),
    )
    hod_approval = next(
        (item for item in approval_dates if item["action"] in ("accept", "forward")),
        None,
    )
    principal_approval = next(
        (item for item in approval_dates if item["action"] == "final_approve"),
        None,
    )
    hod_name = approval.get("hod_name") or "Not recorded"
    hod_title = approval.get("hod_designation") or "HOD approval"
    final_authority = (
        ("office_name", "office_designation", "Certificate Office")
        if r["cert_type"] == "internship"
        else ("principal_name", "principal_designation", "Principal")
    )
    final_name = (
        approval.get(final_authority[0])
        or ("Pending approval" if preview else cert["signed_by"] or final_authority[2])
    )
    final_title = approval.get(final_authority[1]) or final_authority[2]

    c.setFont("Times-Roman", 10)
    c.line(24*mm, 57*mm, 80*mm, 57*mm)
    c.drawCentredString(52*mm, 49*mm, hod_name)
    c.drawCentredString(52*mm, 42*mm, hod_title)
    c.setFont("Times-Roman", 8)
    c.drawCentredString(
        52*mm,
        35*mm,
        f"Reviewed: {hod_approval['created_at'][:10] if hod_approval else 'Not recorded'}",
    )

    c.setFont("Times-Roman", 10)
    c.line(w-80*mm, 57*mm, w-24*mm, 57*mm)
    c.drawCentredString(w-52*mm, 49*mm, final_name)
    c.drawCentredString(w-52*mm, 42*mm, final_title)
    c.setFont("Times-Roman", 8)
    approved_date = (
        principal_approval["created_at"][:10]
        if principal_approval
        else "Pending approval" if preview else cert["issued_at"][:10]
    )
    c.drawCentredString(
        w-52*mm,
        35*mm,
        f"Approved: {approved_date}",
    )

    if preview:
        c.setLineWidth(0.8)
        c.rect(13*mm, 24*mm, 19*mm, 19*mm)
        c.setFont("Times-Roman", 8)
        c.drawString(36*mm, 36*mm, "QR generated on issuance")
        c.drawString(36*mm, 29*mm, "Integrity hash generated on issuance")
        c.saveState()
        c.setFillColor(colors.Color(0.75, 0.12, 0.12, alpha=0.16))
        c.setFont("Helvetica-Bold", 28)
        c.translate(w/2, h/2)
        c.rotate(32)
        c.drawCentredString(0, 0, "PREVIEW - NOT ISSUED")
        c.restoreState()
    else:
        verify_url = f"{public_base_url()}/verify/{cert_id}"
        qr = qrcode.make(verify_url)
        buffer = io.BytesIO()
        qr.save(buffer, format="PNG")
        buffer.seek(0)

        c.drawImage(
            ImageReader(buffer),
            13*mm, 24*mm,
            19*mm, 19*mm
        )

        c.setFont("Times-Roman", 8)
        c.drawString(36*mm, 36*mm, "Scan to verify certificate")
        c.drawString(
            36*mm, 29*mm,
            f"SHA-256: {cert['sha256_hash'][:20]}..."
        )
    c.save()
    return output.getvalue() if preview else None


@app.get("/api/certificates/{cert_id}/download")
def download(cert_id: str, user=Depends(current_user)):
    cert=one("SELECT * FROM certificates WHERE cert_id=?",(cert_id,))
    if not cert: raise HTTPException(404,"Certificate not found")
    require(user, "student", "hod", "principal", "office")
    request_record = one(
        "SELECT * FROM requests WHERE id=?",
        (cert["request_id"],),
    )
    if not request_record or not can_view_request(user, request_record):
        raise HTTPException(403, "You are not authorized to view this certificate")
    return FileResponse(CERT_DIR/f"{cert_id}.pdf", media_type="application/pdf", filename=f"{cert_id}.pdf")

@app.get("/api/verify/{cert_id}") #changed by Anika
def verify(cert_id: str):
    cert = one(
        "SELECT * FROM certificates WHERE cert_id=?",
        (cert_id,)
    )

    if not cert:
        raise HTTPException(404, "Certificate ID not found")

    student = one(
        "SELECT * FROM users WHERE id=?",
        (cert["student_id"],)
    )

    r = one(
        "SELECT * FROM requests WHERE id=?",
        (cert["request_id"],)
    )

    pdf_path = CERT_DIR / f"{cert_id}.pdf"

    try:
        current_hash = calculate_pdf_hash(pdf_path)
        integrity_valid = (
            current_hash == cert["pdf_sha256_hash"]
            and cert["pdf_sha256_hash"] is not None
        )
    except FileNotFoundError:
        integrity_valid = False

    masked = (
        student["login_id"][:3]
        + "•" * (len(student["login_id"]) - 5)
        + student["login_id"][-2:]
    )

    if cert["status"] == "revoked":
        verification_status = "revoked"
    elif not integrity_valid:
        verification_status = "integrity_failed"
    else:
        verification_status = "valid"

    return {
        "status": verification_status,
        "integrity_valid": integrity_valid,
        "cert_id": cert_id,
        "student_name": student["full_name"],
        "masked_usn": masked,
        "programme": student["programme"],
        "certificate_type": r["cert_type"],
        "issued_at": cert["issued_at"],
        "signed_by": cert["signed_by"],
        "hash": cert["sha256_hash"]
    }

@app.get("/verify/{cert_id}", response_class=HTMLResponse) #changed by Anika
def public_verify_page(cert_id: str):
    record = verify(cert_id)

    status = record["status"]

    if status == "valid":
        badge = "Genuine certificate"
        color = "#0d9488"
        message = "The certificate is genuine and its PDF integrity check passed."

    elif status == "revoked":
        badge = "Certificate revoked"
        color = "#b4533d"
        message = "This certificate has been revoked by the institution."

    else:
        badge = "Integrity check failed"
        color = "#b4533d"
        message = "The certificate PDF is missing or has been modified. Its authenticity could not be verified."

    return f"""<!doctype html>
    <html lang='en'>
    <meta charset='utf-8'>
    <meta name='viewport' content='width=device-width,initial-scale=1'>
    <title>{badge} · CertiFlow</title>
    <style>
    body {{
        margin:0;
        background:#fffdf8;
        color:#0f294a;
        font:16px system-ui,sans-serif;
        display:grid;
        place-items:center;
        min-height:100vh
    }}
    main {{
        width:min(560px,calc(100vw - 40px));
        border:1px solid #d9ddd9;
        border-radius:18px;
        padding:38px;
        box-sizing:border-box
    }}
    .brand {{
        color:#0d9488;
        font-weight:700;
        letter-spacing:.08em;
        font-size:12px;
        text-transform:uppercase
    }}
    .badge {{
        display:inline-block;
        margin:28px 0 16px;
        padding:8px 12px;
        border-radius:99px;
        color:#fff;
        background:{color};
        font-size:13px;
        font-weight:700
    }}
    h1 {{
        font-family:Georgia,serif;
        font-size:32px;
        margin:0 0 12px
    }}
    p {{color:#53645f;line-height:1.6}}
    dl {{
        border-top:1px solid #dde2de;
        margin:28px 0 0;
        padding-top:16px;
        display:grid;
        grid-template-columns:1fr 1fr;
        gap:17px
    }}
    dt {{
        font-size:11px;
        text-transform:uppercase;
        color:#67756f
    }}
    dd {{margin:4px 0 0;font-weight:600;font-size:14px}}
    </style>
    <main>
        <div class='brand'>CertiFlow public verification</div>
        <div class='badge'>{badge}</div>
        <h1>{record['certificate_type'].replace('_',' ').title()}</h1>
        <p>{message}</p>
        <dl>
            <div><dt>Certificate ID</dt><dd>{record['cert_id']}</dd></div>
            <div><dt>Student</dt><dd>{record['student_name']}</dd></div>
            <div><dt>University ID</dt><dd>{record['masked_usn']}</dd></div>
            <div><dt>Issued</dt><dd>{record['issued_at'][:10]}</dd></div>
            <div><dt>Programme</dt><dd>{record['programme']}</dd></div>
            <div><dt>Approved by</dt><dd>{record['signed_by']}</dd></div>
        </dl>
    </main>
    </html>"""

@app.get("/api/health")
def health(): return {"status":"ok","demo_mode":DEMO_MODE}

class PrivateAwareStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        private_paths = {
            ".env",
            "students.csv",
            "reviewers.csv",
            "data/certiflow.sqlite3",
        }
        normalized_path = Path(path.replace("\\", "/")).as_posix().casefold()
        if normalized_path in private_paths:
            return Response(status_code=404)
        return await super().get_response(path, scope)


app.mount("/", PrivateAwareStaticFiles(directory=ROOT, html=True), name="frontend")
