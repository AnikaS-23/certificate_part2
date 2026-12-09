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

Students submit a reason separately from the certificate's purpose, with
optional additional information and up to five supporting PDF, PNG, or JPEG
files (10 MB per file). HOD and Principal reviewers can open a request to see
the student's identity and course, application details, attachments, current
status, and approval activity. Rejections require a reason; the reason and
rejecting authority are saved in the request history and shown to the student.
The HOD request history lists requests accepted and forwarded to the Principal
by the HOD (including requests later approved by the Principal) and requests
rejected by the HOD, with current status and any rejection reason. Attachments
are stored outside the static web
root and are downloadable only by the student who submitted the request and
authorized reviewers.

Issued certificates are separate from request details. Bonafide certificates
confirm enrolment and state the selected purpose; internship letters state the
organization, role, dates, and intended use. New PDFs include the recorded HOD
review and Principal approval, certificate number, issue date, QR verification,
and integrity hash. Student reason and extra notes remain in the review record
and are not copied verbatim onto the issued certificate.

Demo records:

| Role | Login ID | DOB |
|---|---|---|
| Student | `1RV22CS041` | `2004-08-15` |
| HOD | `HOD-CS-101` | `1978-03-11` |
| Principal | `PRINCIPAL-001` | `1969-09-22` |
