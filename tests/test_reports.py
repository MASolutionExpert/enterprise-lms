import base64
import hashlib
import io
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.fernet import Fernet
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import load_workbook

from modules.access.models import Grant, Role
from modules.audit.models import AuditEvent
from modules.courses.models import Course, Enrollment
from modules.exams.models import Attempt, Exam
from modules.identity.models import User
from modules.integrations.crypto import encrypt_secret
from modules.organizations.models import Organization
from modules.reports.attendance import calculate_attendance, interval_seconds, merge_intervals
from modules.reports.export import build_workbook, safe_text
from modules.reports.services import course_report
from modules.webinars.models import Webinar, WebinarEvent, WebinarParticipant, WebinarSession
from modules.webinars.webhooks import receive_event

WEBHOOK_SECRET = "report-test-only-secret-not-for-production-extended-to-sixty-four-bytes"


class AttendanceTests(SimpleTestCase):
    def setUp(self):
        self.start = timezone.now() - timedelta(hours=1)
        self.session = SimpleNamespace(created_at=self.start, ended_at=self.at(600))
        self.room = [self.event("room_started", 0)]

    def at(self, seconds):
        return self.start + timedelta(seconds=seconds)

    def event(self, kind, seconds, sid="a"):
        return SimpleNamespace(
            kind=kind,
            occurred_at=self.at(seconds),
            participant_sid=sid,
            provider_id=uuid.uuid4().hex,
        )

    def result(self, events, room=None):
        return calculate_attendance(
            self.session, self.room if room is None else room, events, self.at(1000)
        )

    def test_overlap_reconnect_and_out_of_order(self):
        events = [
            self.event("participant_left", 200),
            self.event("participant_joined", 100),
            self.event("participant_joined", 150, "b"),
            self.event("participant_left", 300, "b"),
            self.event("participant_joined", 400),
            self.event("participant_left", 500),
        ]
        self.assertEqual(self.result(events).seconds, 300)

    def test_duplicate_join_does_not_reset_start(self):
        events = [
            self.event("participant_joined", 100),
            self.event("participant_joined", 150),
            self.event("participant_left", 200),
        ]
        self.assertEqual(self.result(events).seconds, 100)

    def test_missing_leave_closed_by_session_end(self):
        result = self.result([self.event("participant_joined", 100)])
        self.assertEqual(result.seconds, 500)
        self.assertFalse(result.provisional)

    def test_signed_room_finish_is_earliest_end(self):
        room = self.room + [self.event("room_finished", 300)]
        self.assertEqual(self.result([self.event("participant_joined", 100)], room).seconds, 200)

    def test_open_session_provisional_uses_as_of(self):
        self.session.ended_at = None
        result = self.result([self.event("participant_joined", 100)])
        self.assertEqual(result.seconds, 900)
        self.assertTrue(result.provisional)
        self.assertTrue(result.warnings)

    def test_leave_without_join_is_not_invented(self):
        result = self.result([self.event("participant_left", 100)])
        self.assertEqual(result.seconds, 0)
        self.assertTrue(result.warnings)

    def test_before_start_clipped_and_after_end_ignored(self):
        result = self.result(
            [self.event("participant_joined", -100), self.event("participant_left", 700)]
        )
        self.assertEqual(result.seconds, 600)

    def test_missing_room_start_is_flagged(self):
        result = self.result([self.event("participant_joined", 100)], [])
        self.assertEqual(result.seconds, 500)
        self.assertTrue(result.warnings)

    def test_negative_and_zero_intervals_discarded(self):
        self.assertEqual(merge_intervals([(self.at(2), self.at(1)), (self.at(2), self.at(2))]), ())

    def test_cross_session_union_does_not_double_count(self):
        intervals = merge_intervals([(self.at(0), self.at(200)), (self.at(100), self.at(300))])
        self.assertEqual(interval_seconds(intervals), 300)

    def test_invalid_room_range_flagged(self):
        self.session.ended_at = self.at(-1)
        self.assertTrue(self.result([]).warnings)
        self.assertEqual(self.result([]).seconds, 0)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    LMS_ENCRYPTION_KEYS=[Fernet.generate_key().decode()],
)
class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.org = Organization.objects.create(name="گزارش", slug="reports-a")
        cls.foreign = Organization.objects.create(name="دیگر", slug="reports-b")
        cls.root = User.objects.create_superuser("09121234569", "GoodPassword!2030")
        cls.viewer = User.objects.create_user("09121234560", is_staff=True)
        cls.learner = User.objects.create_user("09121234561", first_name="نام اصلی")
        cls.other = User.objects.create_user("09121234562")
        cls.course = Course.objects.create(
            organization=cls.org, title="دوره گزارش", created_by=cls.root, status="published"
        )
        cls.foreign_course = Course.objects.create(
            organization=cls.foreign, title="محرمانه", created_by=cls.root
        )
        cls.role = Role.objects.create(name="report-viewer", organization=cls.org)
        cls.role.capabilities.set(["reports.read"])
        Grant.objects.create(
            user=cls.viewer,
            organization=cls.org,
            role=cls.role,
            resource_type="course",
            resource_id=cls.course.pk,
        )
        cls.enrollment = Enrollment.objects.create(
            course=cls.course, user=cls.learner, created_by=cls.root
        )
        Enrollment.objects.create(
            course=cls.course, user=cls.other, created_by=cls.root, is_active=False
        )
        cls.webinar = Webinar.objects.create(course=cls.course)
        cls.session = WebinarSession.objects.create(
            webinar=cls.webinar,
            room_id="report-room",
            created_by=cls.root,
            server_url="https://media.example.org",
            client_url="https://media.example.org",
            api_key_ciphertext=encrypt_secret("report-test-key"),
            api_secret_ciphertext=encrypt_secret(WEBHOOK_SECRET),
            state="ended",
        )
        cls.start = timezone.now() - timedelta(minutes=20)
        cls.end = cls.start + timedelta(minutes=10)
        WebinarSession.objects.filter(pk=cls.session.pk).update(
            created_at=cls.start, ended_at=cls.end
        )
        cls.session.refresh_from_db()
        cls.participant = WebinarParticipant.objects.create(session=cls.session, user=cls.learner)
        cls.exam = Exam.objects.create(
            course=cls.course, title="آزمون گزارش", created_by=cls.root, status="published"
        )
        cls.draft = Exam.objects.create(course=cls.course, title="بانک مخفی", created_by=cls.root)
        cls.attempt = Attempt.objects.create(
            exam=cls.exam,
            user=cls.learner,
            display_name="نام آزمون",
            started_at=cls.start,
            deadline=cls.end,
            status="submitted",
            score=3,
            total_points=4,
            percent=75,
            passed=True,
            finished_at=cls.end,
        )

    def event(self, kind, seconds, participant=None, sid="a", session=None):
        return WebinarEvent.objects.create(
            provider_id=uuid.uuid4().hex,
            session=session or self.session,
            kind=kind,
            occurred_at=self.start + timedelta(seconds=seconds),
            participant=participant,
            participant_sid=sid if participant else "",
            payload_digest="a" * 64,
        )

    def populated(self):
        self.event("room_started", 0)
        self.event("participant_joined", 60, self.participant)
        self.event("participant_left", 180, self.participant)

    def url(self, export=False, course=None):
        course = course or self.course
        return f"/organizations/{course.organization_id}/courses/{course.pk}/reports/" + (
            "export/" if export else ""
        )

    def report(self, **kwargs):
        return course_report(self.viewer, self.course, {}, **kwargs)

    def test_report_includes_revoked_and_final_score_not_keys(self):
        self.populated()
        report = self.report()
        self.assertEqual(report.total, 2)
        self.assertEqual(report.rows[0]["seconds"], 120)
        self.assertEqual(report.rows[0]["exams"][0]["attempt"].percent, 75)
        self.assertEqual(report.rows[1]["attendance"][0]["label"], "غایب / بدون حضور ثبت‌شده")
        self.assertEqual(len(report.exams), 1)

    def test_only_report_capability_is_discoverable(self):
        self.client.force_login(self.viewer)
        response = self.client.get(f"/organizations/{self.org.pk}/courses/")
        self.assertContains(response, self.course.title)

    def test_read_without_export_denied(self):
        with self.assertRaises(PermissionDenied):
            self.report(export=True)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.post(self.url(True)).status_code, 403)

    def test_export_without_read_denied(self):
        self.role.capabilities.set(["reports.export"])
        with self.assertRaises(PermissionDenied):
            self.report(export=True)

    def test_foreign_scope_and_learner_denied(self):
        with self.assertRaises(PermissionDenied):
            course_report(self.viewer, self.foreign_course, {})
        with self.assertRaises(PermissionDenied):
            course_report(self.learner, self.course, {})
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url(course=self.foreign_course)).status_code, 404)

    def test_inactive_user_org_and_revoked_grant_denied(self):
        for field, instance in [("is_active", self.viewer), ("is_active", self.org)]:
            setattr(instance, field, False)
            with self.assertRaises(PermissionDenied):
                self.report()
            setattr(instance, field, True)
        Grant.objects.filter(user=self.viewer).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            self.report()

    def test_foreign_and_draft_filter_denied(self):
        foreign_exam = Exam.objects.create(
            course=self.foreign_course, title="دیگر", created_by=self.root
        )
        for exam in [foreign_exam, self.draft]:
            with self.assertRaises(PermissionDenied):
                course_report(self.viewer, self.course, {"exam": exam})
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url(), {"exam": foreign_exam.pk}).status_code, 400)

    def test_filters_phone_name_and_revocation(self):
        report = course_report(self.viewer, self.course, {"q": "نام آزمون", "enrollment": "active"})
        self.assertEqual(report.total, 1)
        report = course_report(self.viewer, self.course, {"q": "۹۱۲۱۲۳۴۵۶۲"})
        self.assertEqual(report.total, 1)

    def test_moderator_events_never_count(self):
        self.populated()
        self.participant.is_moderator = True
        self.participant.save()
        self.assertEqual(self.report().rows[0]["seconds"], 0)

    def test_export_bounds_fail_without_silent_truncation(self):
        with patch("modules.reports.services.MAX_ENROLLMENTS", 1):
            with self.assertRaises(ValidationError):
                course_report(self.root, self.course, {}, export=True)
        self.populated()
        with patch("modules.reports.services.MAX_EVENTS", 1):
            with self.assertRaises(ValidationError):
                self.report()
        with patch("modules.reports.services.MAX_DETAILS", 1):
            with self.assertRaises(ValidationError):
                self.report()

    def test_excel_real_sheets_values_and_formula_defense(self):
        self.populated()
        User.objects.filter(pk=self.learner.pk).update(first_name='=HYPERLINK("bad")')
        Exam.objects.filter(pk=self.exam.pk).update(title=" \t@evil")
        report = course_report(self.root, self.course, {}, export=True)
        file = build_workbook(report)
        workbook = load_workbook(file, data_only=False)
        self.assertEqual(workbook.sheetnames, ["راهنما", "فراگیران", "حضور جلسات", "نمرات آزمون"])
        self.assertEqual(workbook["فراگیران"]["F2"].value, 120)
        self.assertEqual(workbook["نمرات آزمون"]["J2"].value, 75)
        self.assertEqual(workbook["نمرات آزمون"]["H3"].value, None)
        self.assertTrue(workbook["فراگیران"]["A2"].value.startswith("'="))
        self.assertEqual(workbook["فراگیران"]["B2"].data_type, "s")
        self.assertTrue(workbook["فراگیران"].sheet_view.rightToLeft)
        for sheet in workbook:
            for row in sheet:
                self.assertFalse(any(cell.data_type == "f" for cell in row))
        workbook.close()
        file.close()

    def test_safe_text_prefixes_controls_and_length(self):
        for text in ["=1+1", "+989121234561", "-1", "@SUM(A1)", " \t=2"]:
            self.assertTrue(safe_text(text).startswith("'"))
        self.assertNotIn("\x00", safe_text("x\x00y"))
        self.assertLessEqual(len(safe_text("=" * 40000)), 32761)

    def test_open_expired_attempt_not_faked_as_zero(self):
        Attempt.objects.filter(pk=self.attempt.pk).delete()
        Attempt.objects.create(
            exam=self.exam,
            user=self.learner,
            display_name="نام",
            started_at=self.start,
            deadline=self.end,
        )
        item = self.report().rows[0]["exams"][0]
        self.assertEqual(item["label"], "در انتظار نهایی‌سازی سرور")
        self.assertIsNone(item["attempt"].score)

    def test_signed_webhook_replay_and_late_event_recompute(self):
        def receive(kind, seconds, identity=None):
            data = {
                "id": uuid.uuid4().hex,
                "event": kind,
                "created_at": int((self.start + timedelta(seconds=seconds)).timestamp()),
                "room": {"room_id": self.session.room_id, "sid": "report-sid"},
            }
            if identity:
                data["participant"] = {"identity": identity, "sid": "connection-1"}
            body = json.dumps(data).encode()
            now = timezone.now()
            token = jwt.encode(
                {
                    "iss": "report-test-key",
                    "nbf": now - timedelta(seconds=1),
                    "exp": now + timedelta(minutes=1),
                    "sha256": base64.b64encode(hashlib.sha256(body).digest()).decode(),
                },
                WEBHOOK_SECRET,
                algorithm="HS256",
            )
            self.assertTrue(receive_event(body, token))
            self.assertFalse(receive_event(body, token))

        receive("room_started", 0)
        receive("participant_joined", 60, self.participant.external_identity)
        first = self.report().rows[0]["seconds"]
        receive("participant_left", 180, self.participant.external_identity)
        self.assertGreater(first, self.report().rows[0]["seconds"])
        self.assertEqual(WebinarEvent.objects.count(), 3)

    def test_ui_private_no_keys_and_filter_preserved(self):
        self.populated()
        self.client.force_login(self.viewer)
        response = self.client.get(self.url(), {"enrollment": "active"})
        self.assertContains(response, "120")
        self.assertContains(response, "75")
        self.assertNotContains(response, "is_correct")
        self.assertNotContains(response, "بانک مخفی")
        self.assertNotContains(response, "دریافت Excel")
        self.assertIn("no-store", response["Cache-Control"])

    def test_export_post_csrf_content_and_audit(self):
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.root)
        self.assertEqual(csrf.post(self.url(True)).status_code, 403)
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(self.url(True)).status_code, 405)
        response = self.client.post(self.url(True), {"enrollment": "active"})
        self.assertEqual(response.status_code, 200)
        data = b"".join(response.streaming_content)
        workbook = load_workbook(io.BytesIO(data))
        self.assertEqual(workbook["فراگیران"].max_row, 2)
        workbook.close()
        self.assertTrue(response.closed)
        self.assertTrue(AuditEvent.objects.filter(action="course_report_export_built").exists())

    def test_throttle_and_invalid_filters(self):
        self.client.force_login(self.root)
        self.assertEqual(self.client.post(self.url(True), {"exam": uuid.uuid4()}).status_code, 400)
        with patch("modules.reports.views.allow_attempt", return_value=False):
            self.assertEqual(self.client.get(self.url()).status_code, 429)
            self.assertEqual(self.client.post(self.url(True)).status_code, 429)

    def test_pagination_and_export_all_filtered_not_current_page(self):
        users = [User(phone=f"+989130000{i:03}", password="!") for i in range(55)]
        User.objects.bulk_create(users)
        Enrollment.objects.bulk_create(
            [Enrollment(course=self.course, user=user, created_by=self.root) for user in users]
        )
        with CaptureQueriesContext(connection) as queries:
            report = self.report(page=1)
        self.assertEqual(len(report.rows), 50)
        self.assertLessEqual(len(queries), 14)
        self.assertEqual(len(self.report(page=2).rows), 7)
        exported = course_report(self.root, self.course, {}, export=True)
        self.assertEqual(len(exported.rows), 57)
        self.client.force_login(self.viewer)
        response = self.client.get(self.url(), {"enrollment": "active"})
        self.assertContains(response, "enrollment=active&amp;page=2")

    def test_report_without_session_never_marks_absent(self):
        WebinarParticipant.objects.all().delete()
        WebinarSession.objects.all().delete()
        report = self.report()
        self.assertEqual(report.rows[0]["attendance"], [])
        self.assertEqual(report.rows[0]["seconds"], 0)

    def test_selected_exam_and_session_same_scope(self):
        report = course_report(
            self.viewer, self.course, {"exam": self.exam, "session": self.session}
        )
        self.assertEqual(len(report.sessions), 1)
        self.assertEqual(len(report.exams), 1)

    def test_user_content_escaped_in_report(self):
        User.objects.filter(pk=self.learner.pk).update(first_name="<script>alert(1)</script>")
        self.client.force_login(self.root)
        response = self.client.get(self.url())
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_readonly_get_does_not_finalize_attempt(self):
        Attempt.objects.filter(pk=self.attempt.pk).delete()
        attempt = Attempt.objects.create(
            exam=self.exam,
            user=self.learner,
            display_name="نام",
            started_at=self.start,
            deadline=self.end,
        )
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(self.url()).status_code, 200)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "active")

    def test_anonymous_redirects_without_data(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(self.learner.phone.encode(), response.content)

    def test_revocation_during_export_closes_file_without_delivery(self):
        self.role.capabilities.set(["reports.read", "reports.export"])
        self.client.force_login(self.viewer)
        built = []

        def revoke_after_build(report):
            file = build_workbook(report)
            built.append(file)
            Grant.objects.filter(user=self.viewer).update(is_active=False)
            return file

        with patch("modules.reports.views.build_workbook", side_effect=revoke_after_build):
            response = self.client.post(self.url(True))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(built[0].closed)
        self.assertFalse(AuditEvent.objects.filter(action="course_report_export_built").exists())
