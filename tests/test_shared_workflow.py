import smtplib
import sqlite3
import tempfile
import unittest
import csv
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

import main
from scripts.import_students import import_students
from scripts.import_roster import import_roster


class SharedWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db = main.DB
        self.original_cert_dir = main.CERT_DIR
        self.original_request_doc_dir = main.REQUEST_DOC_DIR
        self.original_demo_mode = main.DEMO_MODE
        self.original_test_mode = main.TEST_MODE
        self.original_send_otp_email = main.send_otp_email

        main.DB = Path(self.temp_dir.name) / "test.sqlite3"
        main.CERT_DIR = Path(self.temp_dir.name) / "certificates"
        main.REQUEST_DOC_DIR = Path(self.temp_dir.name) / "request_documents"
        main.CERT_DIR.mkdir()
        main.REQUEST_DOC_DIR.mkdir()
        main.DEMO_MODE = True
        main.TEST_MODE = False
        main.bootstrap()

        self.sent_otps = []
        self.sent_notifications = []
        self.otp_sender = patch.object(
            main,
            "send_otp_email",
            side_effect=lambda recipient, code: self.sent_otps.append(
                (recipient, code)
            ),
        )
        self.notification_sender = patch.object(
            main,
            "send_notification_email",
            side_effect=lambda recipient, subject, body: self.sent_notifications.append(
                (recipient, subject, body)
            ),
        )
        self.otp_sender.start()
        self.notification_sender.start()
        self.public_url = patch.dict(
            "os.environ",
            {"CERTIFLOW_PUBLIC_URL": "http://192.168.10.25:8000"},
        )
        self.public_url.start()
        self.client_one = TestClient(main.app)
        self.client_two = TestClient(main.app)

    def tearDown(self):
        self.client_one.close()
        self.client_two.close()
        self.public_url.stop()
        self.notification_sender.stop()
        self.otp_sender.stop()
        main.DB = self.original_db
        main.CERT_DIR = self.original_cert_dir
        main.REQUEST_DOC_DIR = self.original_request_doc_dir
        main.DEMO_MODE = self.original_demo_mode
        main.TEST_MODE = self.original_test_mode
        self.temp_dir.cleanup()

    def login(self, client, role, login_id, email):
        started = client.post(
            "/api/auth/request-otp",
            json={"role": role, "login_id": login_id, "email": email},
        )
        self.assertEqual(started.status_code, 200, started.text)
        payload = started.json()
        verified = client.post(
            "/api/auth/verify-otp",
            json={"login_id": login_id, "code": payload["dev_otp"]},
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        return verified.json()["token"]

    def test_otp_is_dispatched_for_student_hod_and_principal(self):
        accounts = (
            ("student", "1RV22CS041", "aarav.shah@college.edu"),
            ("executive", "HOD-CS-101", "n.rao@college.edu"),
            ("executive", "PRINCIPAL-001", "principal@college.edu"),
        )

        for role, login_id, email in accounts:
            with self.subTest(role=role, login_id=login_id):
                self.login(self.client_one, role, login_id, email)

        self.assertEqual(
            [recipient for recipient, _ in self.sent_otps],
            [email for _, _, email in accounts],
        )

    def test_otp_identifies_office_role_from_assigned_account(self):
        started = self.client_one.post(
            "/api/auth/request-otp",
            json={
                "login_id": "OFFICE-001",
                "email": "office@college.edu",
            },
        )
        self.assertEqual(started.status_code, 200, started.text)
        verified = self.client_one.post(
            "/api/auth/verify-otp",
            json={
                "login_id": "OFFICE-001",
                "code": started.json()["dev_otp"],
            },
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(verified.json()["user"]["role"], "office")

    def test_imported_student_can_only_sign_in_with_otp(self):
        source = Path(self.temp_dir.name) / "students.csv"
        with source.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=["login_id", "full_name", "email", "department"],
            )
            writer.writeheader()
            writer.writerow(
                {
                    "login_id": "1RN25CD026",
                    "full_name": "Test Student",
                    "email": "student.test@example.edu",
                    "department": "CSE (Data Science)",
                }
            )

        with main.conn() as db:
            db.execute(
                "UPDATE users SET email=? WHERE login_id IN (?, ?, ?)",
                (
                    "student.test@example.edu",
                    "1RV22CS041",
                    "HOD-CS-101",
                    "PRINCIPAL-001",
                ),
            )
        self.assertEqual(
            import_students(source, main.DB, restore_demo_emails=True),
            1,
        )
        self.assertEqual(
            main.one(
                "SELECT count(*) AS n FROM users "
                "WHERE lower(email)=lower(?)",
                ("student.test@example.edu",),
            )["n"],
            1,
        )
        legacy_login = self.client_one.post(
            "/api/auth/student-login",
            json={"login_id": "1RN25CD026", "dob": ""},
        )
        self.assertEqual(legacy_login.status_code, 410)
        started = self.client_one.post(
            "/api/auth/request-otp",
            json={
                "login_id": "1RN25CD026",
                "email": "student.test@example.edu",
            },
        )
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(
            self.client_one.post(
                "/api/auth/demo-login?role=student"
            ).status_code,
            403,
        )
        verified = self.client_one.post(
            "/api/auth/verify-otp",
            json={
                "login_id": "1RN25CD026",
                "code": started.json()["dev_otp"],
            },
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(verified.json()["user"]["role"], "student")

    def test_csv_roster_accounts_can_login_and_route_student_requests(self):
        with patch.dict(
            "os.environ",
            {"CERTIFLOW_STUDENTS_CSV": "/etc/secrets/students.csv"},
        ):
            self.assertEqual(
                main.roster_path_from_env(
                    "CERTIFLOW_STUDENTS_CSV",
                    Path("students.csv"),
                ),
                Path("/etc/secrets/students.csv"),
            )

        students = Path(self.temp_dir.name) / "roster-students.csv"
        reviewers = Path(self.temp_dir.name) / "roster-reviewers.csv"
        with students.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=["login_id", "full_name", "email", "department", "programme"],
            )
            writer.writeheader()
            writer.writerow(
                {
                    "login_id": "1RN25CD026",
                    "full_name": "Anika Sharma",
                    "email": "anika@example.edu",
                    "department": "CSE (Data Science)",
                    "programme": "CSE (Data Science)",
                }
            )
        with reviewers.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=[
                    "login_id",
                    "full_name",
                    "email",
                    "department",
                    "role",
                    "designation",
                ],
            )
            writer.writeheader()
            writer.writerows(
                [
                    {
                        "login_id": "HOD-DS-001",
                        "full_name": "Demo HOD DS",
                        "email": "hod@example.edu",
                        "department": "CSE (Data Science)",
                        "role": "hod",
                        "designation": "Head of Department",
                    },
                    {
                        "login_id": "PRINCIPAL-001",
                        "full_name": "Dr. Kavita Menon",
                        "email": "principal@example.edu",
                        "role": "principal",
                        "designation": "Principal",
                    },
                    {
                        "login_id": "OFFICE-001",
                        "full_name": "CertiFlow Office",
                        "email": "office@example.edu",
                        "role": "office",
                        "designation": "Certificate Office",
                    },
                ]
            )

        self.assertEqual(
            import_roster(students, reviewers, main.DB),
            {"students": 1, "reviewers": 3},
        )
        for private_path in (
            "/students.csv",
            "/reviewers.csv",
            "/data/certiflow.sqlite3",
            "/.env",
        ):
            with self.subTest(path=private_path):
                self.assertEqual(self.client_one.get(private_path).status_code, 404)

        student_token = self.login(
            self.client_one,
            "student",
            "1RN25CD026",
            "anika@example.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-DS-001",
            "hod@example.edu",
        )
        principal_token = self.login(
            self.client_two,
            "executive",
            "PRINCIPAL-001",
            "principal@example.edu",
        )
        office_token = self.login(
            self.client_two,
            "executive",
            "OFFICE-001",
            "office@example.edu",
        )

        created = self.client_one.post(
            "/api/requests",
            headers={"Authorization": f"Bearer {student_token}"},
            json={"cert_type": "bonafide", "purpose": "Scholarship"},
        )
        self.assertEqual(created.status_code, 200, created.text)
        queue = self.client_two.get(
            "/api/executive/queue",
            headers={"Authorization": f"Bearer {hod_token}"},
        )
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertEqual(queue.json()["items"][0]["id"], created.json()["request_id"])
        self.assertTrue(principal_token)
        self.assertTrue(office_token)

    def test_demo_login_is_limited_to_explicit_staff_demo_accounts(self):
        denied_student = self.client_one.post("/api/auth/demo-login?role=student")
        allowed_office = self.client_one.post("/api/auth/demo-login?role=office")
        self.assertEqual(denied_student.status_code, 403)
        self.assertEqual(allowed_office.status_code, 200, allowed_office.text)
        self.assertEqual(allowed_office.json()["user"]["login_id"], "OFFICE-001")

    def test_otp_refuses_a_mailbox_registered_to_multiple_accounts(self):
        with main.conn() as db:
            db.execute(
                "UPDATE users SET email=? WHERE login_id=?",
                ("aarav.shah@college.edu", "HOD-CS-101"),
            )
        response = self.client_one.post(
            "/api/auth/request-otp",
            json={
                "login_id": "HOD-CS-101",
                "email": "aarav.shah@college.edu",
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("multiple accounts", response.json()["detail"])

    def test_request_requires_a_unique_hod_for_the_student_department(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        with main.conn() as db:
            db.execute(
                "UPDATE users SET department=? WHERE login_id=?",
                ("Data Science", "1RV22CS041"),
            )
        response = self.client_one.post(
            "/api/requests",
            headers={"Authorization": f"Bearer {student_token}"},
            json={"cert_type": "bonafide", "purpose": "Scholarship"},
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("unique HOD", response.json()["detail"])

    def test_otp_smtp_auth_error_explains_required_gmail_app_password(self):
        smtp_patch = patch.object(main.smtplib, "SMTP_SSL")

        with (
            patch.object(main, "DEMO_MODE", False),
            patch.object(main, "GMAIL_ADDRESS", "sender@gmail.com"),
            patch.object(main, "GMAIL_APP_PASSWORD", "testpassword"),
            smtp_patch as smtp,
        ):
            smtp_server = smtp.return_value.__enter__.return_value
            smtp_server.login.side_effect = smtplib.SMTPAuthenticationError(
                535,
                b"authentication failed",
            )
            with self.assertRaises(HTTPException) as raised:
                self.original_send_otp_email("student@example.com", "123456")

        self.assertEqual(raised.exception.status_code, 502)
        self.assertIn("Google app password", raised.exception.detail)
        smtp_server.login.assert_called_once_with("sender@gmail.com", "testpassword")

    def test_otp_smtp_connection_error_points_to_firewall_and_port(self):
        smtp_patch = patch.object(
            main.smtplib,
            "SMTP_SSL",
            side_effect=OSError("connection refused"),
        )

        with (
            patch.object(main, "DEMO_MODE", False),
            patch.object(main, "GMAIL_ADDRESS", "sender@gmail.com"),
            patch.object(main, "GMAIL_APP_PASSWORD", "testpassword"),
            smtp_patch,
        ):
            with self.assertRaises(HTTPException) as raised:
                self.original_send_otp_email("student@example.com", "123456")

        self.assertEqual(raised.exception.status_code, 503)
        self.assertIn("port 465", raised.exception.detail)

    def test_reviewers_can_preview_draft_without_issuing_certificate(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-CS-101",
            "n.rao@college.edu",
        )
        student_headers = {"Authorization": f"Bearer {student_token}"}
        hod_headers = {"Authorization": f"Bearer {hod_token}"}
        created = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={"cert_type": "bonafide", "purpose": "Scholarship"},
        )
        self.assertEqual(created.status_code, 200, created.text)
        request_id = created.json()["request_id"]

        preview = self.client_two.get(
            f"/api/requests/{request_id}/preview",
            headers=hod_headers,
        )

        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.headers["content-type"], "application/pdf")
        self.assertTrue(preview.content.startswith(b"%PDF-"))
        self.assertIsNone(
            main.one("SELECT cert_id FROM certificates WHERE request_id=?", (request_id,))
        )
        self.assertEqual(
            main.one("SELECT status FROM requests WHERE id=?", (request_id,))["status"],
            "hod_review",
        )
        self.assertFalse((main.CERT_DIR / "PREVIEW.pdf").exists())
        denied = self.client_one.get(
            f"/api/requests/{request_id}/preview",
            headers=student_headers,
        )
        self.assertEqual(denied.status_code, 403)

    def test_two_clients_complete_email_workflow_and_share_requests(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-CS-101",
            "n.rao@college.edu",
        )
        principal_token = self.login(
            self.client_two,
            "executive",
            "PRINCIPAL-001",
            "principal@college.edu",
        )

        student_headers = {"Authorization": f"Bearer {student_token}"}
        hod_headers = {"Authorization": f"Bearer {hod_token}"}
        principal_headers = {"Authorization": f"Bearer {principal_token}"}

        page = self.client_two.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("app.js?v=9", page.text)
        script = self.client_two.get("/app.js?v=8")
        self.assertEqual(script.status_code, 200)
        self.assertIn("}, 30000);", script.text)

        with patch.object(main.qrcode, "make", wraps=main.qrcode.make) as qr_make:
            created = self.client_one.post(
                "/api/requests",
                headers=student_headers,
                json={"cert_type": "bonafide", "purpose": "Scholarship"},
            )
            self.assertEqual(created.status_code, 200, created.text)
            request_id = created.json()["request_id"]

            visible_to_hod = self.client_two.get(
                "/api/executive/queue",
                headers=hod_headers,
            )
            self.assertEqual(visible_to_hod.status_code, 200)
            self.assertEqual(
                visible_to_hod.json()["items"][0]["id"],
                request_id,
            )

            forwarded = self.client_two.post(
                "/api/executive/decision",
                headers=hod_headers,
                json={"request_id": request_id, "action": "forward"},
            )
            self.assertEqual(forwarded.status_code, 200, forwarded.text)
            self.assertEqual(forwarded.json()["status"], "principal_review")

            approved = self.client_two.post(
                "/api/executive/decision",
                headers=principal_headers,
                json={"request_id": request_id, "action": "final_approve"},
            )
            self.assertEqual(approved.status_code, 200, approved.text)
            self.assertEqual(approved.json()["status"], "approved")

        self.assertEqual(
            qr_make.call_args.args[0],
            f"http://192.168.10.25:8000/verify/"
            f"{main.one('SELECT cert_id FROM certificates WHERE request_id=?', (request_id,))['cert_id']}",
        )
        certificate = main.one(
            "SELECT * FROM certificates WHERE request_id=?",
            (request_id,),
        )
        self.assertEqual(certificate["signed_by"], "Dr. Kavita Menon")
        self.assertTrue((main.CERT_DIR / f"{certificate['cert_id']}.pdf").is_file())
        student_requests = self.client_two.get(
            "/api/requests/mine",
            headers=student_headers,
        )
        self.assertEqual(student_requests.status_code, 200)
        self.assertEqual(student_requests.json()[0]["status"], "approved")

        rejected_request = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={"cert_type": "bonafide", "purpose": "Bank account"},
        )
        self.assertEqual(rejected_request.status_code, 200)
        missing_reason = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={
                "request_id": rejected_request.json()["request_id"],
                "action": "reject",
                "reason": "   ",
            },
        )
        self.assertEqual(missing_reason.status_code, 422)
        rejection = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={
                "request_id": rejected_request.json()["request_id"],
                "action": "reject",
                "reason": "Incomplete supporting details",
            },
        )
        self.assertEqual(rejection.status_code, 200, rejection.text)
        self.assertEqual(
            main.one(
                "SELECT rejection_reason FROM requests WHERE id=?",
                (rejected_request.json()["request_id"],),
            )["rejection_reason"],
            "Incomplete supporting details",
        )
        self.assertEqual(rejection.json()["status"], "rejected")

        subjects = [subject for _, subject, _ in self.sent_notifications]
        self.assertTrue(any("New Bonafide Request" in subject for subject in subjects))
        self.assertTrue(any("Request Awaiting Your Approval" in subject for subject in subjects))
        self.assertTrue(any("Certificate Has Been Approved" in subject for subject in subjects))
        self.assertTrue(any("Update on Your Certificate Request" in subject for subject in subjects))
        self.assertEqual(
            [recipient for recipient, _, _ in self.sent_notifications],
            [
                "n.rao@college.edu",
                "principal@college.edu",
                "aarav.shah@college.edu",
                "n.rao@college.edu",
                "aarav.shah@college.edu",
            ],
        )

    def test_hod_accept_routes_to_principal_and_history_includes_decisions(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-CS-101",
            "n.rao@college.edu",
        )
        principal_token = self.login(
            self.client_two,
            "executive",
            "PRINCIPAL-001",
            "principal@college.edu",
        )
        student_headers = {"Authorization": f"Bearer {student_token}"}
        hod_headers = {"Authorization": f"Bearer {hod_token}"}
        principal_headers = {"Authorization": f"Bearer {principal_token}"}

        accepted = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={"cert_type": "bonafide", "purpose": "Scholarship"},
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        accepted_id = accepted.json()["request_id"]
        principal_cannot_preview_before_forward = self.client_two.get(
            f"/api/requests/{accepted_id}/preview",
            headers=principal_headers,
        )
        self.assertEqual(
            principal_cannot_preview_before_forward.status_code,
            403,
        )

        decision = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={"request_id": accepted_id, "action": "accept"},
        )
        self.assertEqual(decision.status_code, 200, decision.text)
        self.assertEqual(decision.json()["status"], "principal_review")

        principal_queue = self.client_two.get(
            "/api/executive/queue",
            headers=principal_headers,
        )
        self.assertEqual(principal_queue.status_code, 200)
        self.assertEqual(
            [request["id"] for request in principal_queue.json()["items"]],
            [accepted_id],
        )
        self.assertEqual(principal_queue.json()["summary"]["received"], 1)
        forwarded_history = self.client_two.get(
            "/api/executive/queue?status=history",
            headers=principal_headers,
        )
        self.assertEqual(forwarded_history.status_code, 200)
        self.assertEqual(
            forwarded_history.json()["items"][0]["status"],
            "principal_review",
        )

        approved = self.client_two.post(
            "/api/executive/decision",
            headers=principal_headers,
            json={"request_id": accepted_id, "action": "final_approve"},
        )
        self.assertEqual(approved.status_code, 200, approved.text)

        rejected = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={"cert_type": "bonafide", "purpose": "Bank account"},
        )
        self.assertEqual(rejected.status_code, 200, rejected.text)
        rejected_id = rejected.json()["request_id"]
        rejection = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={
                "request_id": rejected_id,
                "action": "reject",
                "reason": "Incomplete supporting details",
            },
        )
        self.assertEqual(rejection.status_code, 200, rejection.text)

        principal_rejected = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={"cert_type": "bonafide", "purpose": "Passport / visa"},
        )
        self.assertEqual(principal_rejected.status_code, 200, principal_rejected.text)
        principal_rejected_id = principal_rejected.json()["request_id"]
        forwarded = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={"request_id": principal_rejected_id, "action": "forward"},
        )
        self.assertEqual(forwarded.status_code, 200, forwarded.text)
        missing_principal_reason = self.client_two.post(
            "/api/executive/decision",
            headers=principal_headers,
            json={"request_id": principal_rejected_id, "action": "reject"},
        )
        self.assertEqual(missing_principal_reason.status_code, 422)
        principal_rejection = self.client_two.post(
            "/api/executive/decision",
            headers=principal_headers,
            json={
                "request_id": principal_rejected_id,
                "action": "reject",
                "reason": "Purpose does not meet the eligibility criteria",
            },
        )
        self.assertEqual(principal_rejection.status_code, 200, principal_rejection.text)

        history = self.client_two.get(
            "/api/executive/queue?status=history",
            headers=principal_headers,
        )
        self.assertEqual(history.status_code, 200)
        history_items = {request["id"]: request for request in history.json()["items"]}
        self.assertEqual(history_items[accepted_id]["status"], "approved")
        self.assertNotIn(rejected_id, history_items)
        self.assertEqual(
            history_items[principal_rejected_id]["rejection_reason"],
            "Purpose does not meet the eligibility criteria",
        )
        principal_summary = history.json()["summary"]
        self.assertEqual(principal_summary["received"], 2)
        self.assertEqual(principal_summary["approved"], 1)
        self.assertEqual(principal_summary["rejected"], 1)
        self.assertEqual(history_items[accepted_id]["certificate"]["status"], "valid")
        hod_history = self.client_two.get(
            "/api/executive/queue?status=history",
            headers=hod_headers,
        )
        self.assertEqual(hod_history.status_code, 200)
        hod_history_items = {
            request["id"]: request for request in hod_history.json()["items"]
        }
        self.assertEqual(
            {accepted_id, rejected_id, principal_rejected_id},
            set(hod_history_items),
        )
        self.assertEqual(
            hod_history_items[principal_rejected_id]["status"],
            "rejected",
        )
        student_history = self.client_one.get(
            "/api/requests/mine",
            headers=student_headers,
        )
        self.assertEqual(student_history.status_code, 200)
        student_items = {request["id"]: request for request in student_history.json()}
        self.assertEqual(student_items[rejected_id]["status"], "rejected")
        self.assertEqual(
            student_items[rejected_id]["rejection_reason"],
            "Incomplete supporting details",
        )
        rejection_event = next(
            event for event in student_items[rejected_id]["history"]
            if event["action"] == "reject"
        )
        self.assertEqual(rejection_event["actor_role"], "hod")
        principal_rejection_event = next(
            event for event in student_items[principal_rejected_id]["history"]
            if event["action"] == "reject"
        )
        self.assertEqual(principal_rejection_event["actor_role"], "principal")
        self.assertEqual(
            principal_rejection_event["note"],
            "Purpose does not meet the eligibility criteria",
        )
        self.assertTrue(student_items[rejected_id]["timeline"][1]["complete"])
        self.assertFalse(student_items[rejected_id]["timeline"][2]["complete"])

    def test_internship_routes_to_office_and_office_issues_certificate(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-CS-101",
            "n.rao@college.edu",
        )
        principal_token = self.login(
            self.client_two,
            "executive",
            "PRINCIPAL-001",
            "principal@college.edu",
        )
        office_token = self.login(
            self.client_two,
            "executive",
            "OFFICE-001",
            "office@college.edu",
        )
        student_headers = {"Authorization": f"Bearer {student_token}"}
        hod_headers = {"Authorization": f"Bearer {hod_token}"}
        principal_headers = {"Authorization": f"Bearer {principal_token}"}
        office_headers = {"Authorization": f"Bearer {office_token}"}
        created = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={
                "cert_type": "internship",
                "purpose": "Submit to internship organisation",
                "company_name": "Example Labs",
                "domain_role": "Software Intern",
                "start_date": "2026-06-01",
                "end_date": "2026-08-31",
                "reason": "The organisation requires institutional permission.",
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        request_id = created.json()["request_id"]

        forwarded = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={"request_id": request_id, "action": "accept"},
        )
        self.assertEqual(forwarded.status_code, 200, forwarded.text)
        self.assertEqual(forwarded.json()["status"], "office_review")

        principal_queue = self.client_two.get(
            "/api/executive/queue",
            headers=principal_headers,
        )
        office_queue = self.client_two.get(
            "/api/executive/queue",
            headers=office_headers,
        )
        self.assertEqual(principal_queue.status_code, 200)
        self.assertEqual(principal_queue.json()["items"], [])
        self.assertEqual(
            [request["id"] for request in office_queue.json()["items"]],
            [request_id],
        )

        draft = self.client_two.get(
            f"/api/requests/{request_id}/preview",
            headers=office_headers,
        )
        self.assertEqual(draft.status_code, 200, draft.text)
        self.assertEqual(draft.headers["content-type"], "application/pdf")
        unauthorized_draft = self.client_two.get(
            f"/api/requests/{request_id}/preview",
            headers=principal_headers,
        )
        self.assertEqual(unauthorized_draft.status_code, 403)
        unauthorized_decision = self.client_two.post(
            "/api/executive/decision",
            headers=principal_headers,
            json={"request_id": request_id, "action": "final_approve"},
        )
        self.assertEqual(unauthorized_decision.status_code, 403)

        issued = self.client_two.post(
            "/api/executive/decision",
            headers=office_headers,
            json={"request_id": request_id, "action": "final_approve"},
        )
        self.assertEqual(issued.status_code, 200, issued.text)
        request = main.one(
            "SELECT r.*, c.cert_id, c.signed_by FROM requests r "
            "JOIN certificates c ON c.request_id=r.id WHERE r.id=?",
            (request_id,),
        )
        self.assertEqual(request["status"], "approved")
        self.assertIsNotNone(request["office_id"])
        self.assertEqual(request["signed_by"], "CertiFlow Office")

        rejected_request = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            json={
                "cert_type": "internship",
                "purpose": "Submit to internship organisation",
                "company_name": "Example Labs",
                "domain_role": "Software Intern",
                "start_date": "2026-06-01",
                "end_date": "2026-08-31",
                "reason": "The organisation requires institutional permission.",
            },
        )
        self.assertEqual(rejected_request.status_code, 200, rejected_request.text)
        rejected_id = rejected_request.json()["request_id"]
        forwarded_rejection = self.client_two.post(
            "/api/executive/decision",
            headers=hod_headers,
            json={"request_id": rejected_id, "action": "forward"},
        )
        self.assertEqual(forwarded_rejection.status_code, 200)
        rejection = self.client_two.post(
            "/api/executive/decision",
            headers=office_headers,
            json={
                "request_id": rejected_id,
                "action": "reject",
                "reason": "Internship dates require correction.",
            },
        )
        self.assertEqual(rejection.status_code, 200, rejection.text)

        completed = self.client_two.get(
            "/api/executive/queue?status=completed",
            headers=office_headers,
        )
        completed_items = {
            item["id"]: item for item in completed.json()["items"]
        }
        self.assertEqual(set(completed_items), {request_id, rejected_id})
        self.assertEqual(
            completed_items[rejected_id]["rejection_reason"],
            "Internship dates require correction.",
        )
        certificate_pdf = self.client_two.get(
            f"/api/certificates/{request['cert_id']}/download",
            headers=office_headers,
        )
        self.assertEqual(certificate_pdf.status_code, 200)
        self.assertEqual(certificate_pdf.headers["content-type"], "application/pdf")

    def test_request_details_include_reason_notes_and_private_documents(self):
        student_token = self.login(
            self.client_one,
            "student",
            "1RV22CS041",
            "aarav.shah@college.edu",
        )
        hod_token = self.login(
            self.client_two,
            "executive",
            "HOD-CS-101",
            "n.rao@college.edu",
        )
        other_student_token = self.login(
            self.client_two,
            "student",
            "1RV22CS022",
            "meera.nair@college.edu",
        )
        student_headers = {"Authorization": f"Bearer {student_token}"}
        hod_headers = {"Authorization": f"Bearer {hod_token}"}
        other_student_headers = {"Authorization": f"Bearer {other_student_token}"}
        proof_content = b"%PDF-1.4\nSupport document"
        invalid_upload = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            data={
                "cert_type": "bonafide",
                "purpose": "Scholarship",
                "reason": "Proof is required.",
            },
            files=[("documents", ("not-a-pdf.pdf", b"not a PDF", "application/pdf"))],
        )
        self.assertEqual(invalid_upload.status_code, 422)

        created = self.client_one.post(
            "/api/requests",
            headers=student_headers,
            data={
                "cert_type": "bonafide",
                "purpose": "Scholarship",
                "reason": "The scholarship application requires proof of enrolment.",
                "additional_info": "Please process before the application deadline.",
                "mobile_number": "+91 9876543210",
            },
            files=[
                (
                    "documents",
                    ("enrollment-proof.pdf", proof_content, "application/pdf"),
                )
            ],
        )
        self.assertEqual(created.status_code, 200, created.text)
        request_id = created.json()["request_id"]

        queue = self.client_two.get(
            "/api/executive/queue",
            headers=hod_headers,
        )
        self.assertEqual(queue.status_code, 200)
        request = queue.json()["items"][0]
        self.assertEqual(request["id"], request_id)
        self.assertEqual(request["reason"], "The scholarship application requires proof of enrolment.")
        self.assertEqual(request["purpose"], "Scholarship")
        self.assertEqual(request["additional_info"], "Please process before the application deadline.")
        self.assertEqual(request["mobile_number"], "+91 9876543210")
        self.assertEqual(request["student"]["department"], "Computer Science")
        self.assertEqual(request["student"]["programme"], "B.E. Computer Science")
        self.assertEqual(request["documents"][0]["original_name"], "enrollment-proof.pdf")
        self.assertTrue(any(event["action"] == "submitted" for event in request["history"]))
        self.assertTrue(any(event["action"] == "document_uploaded" for event in request["history"]))

        document_id = request["documents"][0]["id"]
        downloaded = self.client_two.get(
            f"/api/requests/{request_id}/documents/{document_id}",
            headers=hod_headers,
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, proof_content)

        denied = self.client_two.get(
            f"/api/requests/{request_id}/documents/{document_id}",
            headers=other_student_headers,
        )
        self.assertEqual(denied.status_code, 403)

    def test_existing_request_database_is_migrated_for_new_details(self):
        legacy_db = Path(self.temp_dir.name) / "legacy.sqlite3"
        db = sqlite3.connect(legacy_db)
        try:
            db.execute(
                """
                CREATE TABLE requests (
                    id TEXT PRIMARY KEY, student_id INTEGER NOT NULL,
                    cert_type TEXT NOT NULL, purpose TEXT, company_name TEXT,
                    start_date TEXT, end_date TEXT, domain_role TEXT,
                    status TEXT NOT NULL, rejection_reason TEXT,
                    assigned_hod_id INTEGER, hod_id INTEGER, principal_id INTEGER,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                )
                """
            )
            db.commit()
        finally:
            db.close()

        original_db = main.DB
        try:
            main.DB = legacy_db
            main.bootstrap()
            db = sqlite3.connect(legacy_db)
            try:
                columns = {
                    row[1] for row in db.execute("PRAGMA table_info(requests)")
                }
            finally:
                db.close()
            self.assertTrue(
                {
                    "mobile_number",
                    "reason",
                    "additional_info",
                    "office_id",
                }.issubset(columns)
            )
        finally:
            main.DB = original_db


if __name__ == "__main__":
    unittest.main()
