# CertiFlow Portal

Full-stack MVP for the revised Student Certificate Portal PRD.

## Run locally

```powershell
py -m pip install -r requirements.txt
py -m uvicorn main:app --host 0.0.0.0 --port 8000
```

On the host laptop, open `http://127.0.0.1:8000`. To use the same running
backend from a second laptop:

1. Connect both laptops to the same trusted private network.
2. On the host laptop, run `ipconfig` and note its active adapter's IPv4 address.
3. If Windows Firewall blocks access, allow inbound TCP port 8000 on the
   **Private** profile (run PowerShell as Administrator):
   `New-NetFirewallRule -DisplayName "CertiFlow 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private`
4. On the second laptop, open `http://<host-laptop-ip>:8000` (replace the
   placeholder with the host's IPv4 address). Keep the host app running.

Both browsers then use the same FastAPI process and SQLite database; do not
start a second backend on the other laptop.

## Email and verification URL

Copy `.env.example` to `.env`, set `CERTIFLOW_GMAIL` and
`CERTIFLOW_GMAIL_APP_PASSWORD` to a Gmail address and its Google app password,
then set `CERTIFLOW_DEMO_MODE=false` for real email delivery. Use actual
institutional email addresses in the user records. Create the app password in
Google Account settings after enabling 2-Step Verification; do not use your
regular Gmail password. Restart the backend after changing `.env`. Spaces in
Google's displayed app password are accepted. Demo mode prints the OTP locally
and returns it as `dev_otp`; never use demo mode for real accounts.

If OTP sending reports a problem, the login screen now distinguishes a
rejected Gmail app password from a blocked connection to SMTP port 465 or a
rejected recipient. Do not share the app password in chat or logs.

Set `CERTIFLOW_PUBLIC_URL` in `.env` to
`http://<host-laptop-ip>:8000` before issuing certificates. When it is unset,
the app tries to detect the host's LAN address. The URL is embedded in new
certificate QR codes, so issue new PDFs if the host address changes.

## Request review and supporting documents

The full-screen sign-in uses one account ID and institutional email OTP form;
the server assigns the dashboard from the authenticated account. Students
cannot choose a department or HOD: the request is matched to the HOD assigned
to the student's department, and submission is blocked if that mapping is
missing or ambiguous.

To register student accounts, create a private UTF-8 CSV with the columns
`login_id,full_name,email,department,programme` and run:

```powershell
py scripts\import_students.py C:\private\students.csv
```

Keep both roster files private and out of source control; place them beside
`main.py` on the machine running the backend. When both `students.csv` and
`reviewers.csv` are present, the backend imports or updates those accounts at
startup. The student CSV uses
`login_id,full_name,email,department,programme`; the reviewer CSV uses
`login_id,full_name,email,department,role,designation`. Reviewer roles must be
`hod`, `principal`, or `office`; leave department blank for Principal and
Office accounts. IDs and email addresses must be unique across both files,
and HOD department names must exactly match their students' department names.
The import is atomic: invalid or conflicting roster data prevents startup
instead of partially changing accounts. In demo mode, sign-in displays the
verification code; with demo mode disabled, each account receives an OTP at
its registered email address.

For Render, upload the two private CSVs as Secret Files named `students.csv`
and `reviewers.csv`, then set `CERTIFLOW_STUDENTS_CSV=/etc/secrets/students.csv`
and `CERTIFLOW_REVIEWERS_CSV=/etc/secrets/reviewers.csv` in the service's
environment. Save and deploy the changes; the backend imports both files at
startup without adding personal data to Git.

The database is updated by USN; a USN already assigned to a staff role is
refused, and an email already assigned to a different account is rejected.
Keep the CSV outside source control, and import the verified roster into each
deployed database. A student's email must be confirmed before their account is
imported, because OTPs are sent only to that registered address.
For a demo database where a built-in seeded account has been given a student's
mailbox, `--restore-demo-emails` restores the verified built-in examples before
import; the importer checks the seeded IDs, roles, and names before changing
those records. OTP requests are refused whenever a mailbox is still assigned
to more than one account.
Students must use OTP; the demo-login endpoint rejects student accounts. In
demo mode it accepts only the explicitly seeded HOD, Principal, or Office
demo IDs. Keep `CERTIFLOW_DEMO_MODE=false` for deployment and configure real,
unique institutional emails for staff there.

Students submit a reason separately from the certificate's purpose, with
optional additional information and up to five supporting PDF, PNG, or JPEG
files (10 MB per file). HOD, Principal, and Office reviewers can open authorized requests to see
the student's identity and course, application details, attachments, current
status, and approval activity. Bonafide requests route from the department HOD
to the Principal; internship permission requests route from the HOD to the
Office. Only the Principal can issue bonafide certificates, and only the
Office can issue internship permission letters. Rejections require a reason; the reason and
rejecting authority are saved in the request history and shown to the student.
The HOD request history lists requests handled by that department, including
requests forwarded to the Principal or Office and requests rejected by the HOD.
Attachments
are stored outside the static web
root and are downloadable only by the student who submitted the request and
authorized reviewers.

Issued certificates are separate from request details. Bonafide certificates
confirm enrolment and state the selected purpose; internship letters state the
organization, role, dates, and intended use. New PDFs include the recorded HOD
review and the appropriate final authority's approval, certificate number, issue date, QR verification,
and integrity hash. Student reason and extra notes remain in the review record
and are not copied verbatim onto the issued certificate.

The Student dashboard initially displays the five most recent requests; use
**See more requests** to reveal older entries. Reviewers can open request
history from the queue. While a request is under review, reviewers can open a
watermarked draft PDF; the certificate number, QR verification, integrity hash,
and final approval records are added only when the certificate is issued.
Issued certificates can also be previewed or downloaded. Live dashboard
refresh runs every 30 seconds while the page is visible; login, request
submission, and review decisions still trigger immediate refreshes.

Demo records:

| Role | Login ID | DOB |
|---|---|---|
| Student | `1RV22CS041` | `2004-08-15` |
| HOD | `HOD-CS-101` | `1978-03-11` |
| Principal | `PRINCIPAL-001` | `1969-09-22` |
| Office | `OFFICE-001` | `1980-01-01` |
