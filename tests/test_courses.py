import io
import threading
import uuid
import zipfile
from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook

from modules.access.models import Grant, Role
from modules.access.policy import has_capability
from modules.courses.forms import CourseForm
from modules.courses.importing import MAX_UPLOAD, parse_phones
from modules.courses.models import Course, Enrollment
from modules.courses.services import (
    enroll_phones,
    learner_enrollments,
    management_courses,
    revoke_enrollment,
    save_course,
)
from modules.identity.models import SMSDevice, User
from modules.identity.otp import eligible_learner
from modules.organizations.models import Organization


def xlsx(rows, second_sheet=False):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    if second_sheet:
        workbook.create_sheet("extra")
    stream = io.BytesIO()
    workbook.save(stream)
    return SimpleUploadedFile("phones.xlsx", stream.getvalue())


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver"])
class CourseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.a = Organization.objects.create(name="الف", slug="course-a")
        cls.b = Organization.objects.create(name="ب", slug="course-b")
        cls.manager = User.objects.create_user("09121234560", "GoodPassword!2030", is_staff=True)
        cls.learner = User.objects.create_user("09121234561", first_name="Original")
        cls.other = User.objects.create_user("09121234562")
        cls.role = Role.objects.get(name="operator", organization=None)
        Grant.objects.create(user=cls.manager, organization=cls.a, role=cls.role)
        cls.course = save_course(cls.manager, cls.a, {"title": "دوره مجاز", "status": "published"})
        cls.draft = save_course(cls.manager, cls.a, {"title": "Draft"})
        cls.foreign = Course.objects.create(
            organization=cls.b,
            created_by=cls.manager,
            title="Private foreign course",
            status="published",
        )
        enroll_phones(cls.manager, cls.course.pk, [cls.learner.phone])

    def manager_client(self):
        self.client.force_login(self.manager)
        return self.client

    def learner_client(self):
        self.client.force_login(self.learner)
        device = SMSDevice.objects.create(
            user=self.learner, name="test-only-session", consumed_at=timezone.now()
        )
        session = self.client.session
        session["otp_device_id"] = device.persistent_id
        session["auth_method"] = "sms"
        session.save()
        return self.client

    def path(self, course=None, suffix=""):
        course = course or self.course
        return f"/organizations/{course.organization_id}/courses/{course.pk}/{suffix}"

    def test_single_multiple_normalize_and_deduplicate(self):
        result = parse_phones("۰۹۱۲۱۲۳۴۵۶۱", "+989121234561،09121234562\n٠٩١٢١٢٣٤٥٦٢")
        self.assertEqual(result.phones, [self.learner.phone, self.other.phone])
        self.assertEqual(result.duplicates, 2)
        self.assertFalse(result.errors)

    def test_row_errors_no_invalid_phone_echo(self):
        result = parse_phones(multiple="09121234561,<script>bad</script>")
        self.assertEqual(len(result.errors), 1)
        self.assertNotIn("<script>", str(result.errors))

    def test_excel_header_text_numeric_and_duplicate(self):
        result = parse_phones(
            uploaded=xlsx([["شماره تماس"], ["۰۹۱۲۱۲۳۴۵۶۱"], [9121234562], ["+989121234561"]])
        )
        self.assertEqual(result.phones, [self.learner.phone, self.other.phone])
        self.assertEqual(result.duplicates, 1)

    def test_excel_formulas_dates_bool_error_are_rejected(self):
        result = parse_phones(
            uploaded=xlsx([["=1+1"], [True], [timezone.now().replace(tzinfo=None)], ["#VALUE!"]])
        )
        self.assertEqual(len(result.errors), 4)
        self.assertFalse(result.phones)

    def test_excel_extra_column_or_sheet_rejected(self):
        for upload in [xlsx([["09121234561", "hidden"]]), xlsx([["09121234561"]], True)]:
            with self.assertRaises(ValidationError):
                parse_phones(uploaded=upload)

    def test_empty_invalid_or_oversized_upload(self):
        for upload in [
            SimpleUploadedFile("phones.xls", b"x"),
            SimpleUploadedFile("phones.xlsx", b"not zip"),
            SimpleUploadedFile("phones.xlsx", b"x" * (MAX_UPLOAD + 1)),
            xlsx([]),
        ]:
            with self.assertRaises(ValidationError):
                parse_phones(uploaded=upload)

    def test_zip_bomb_rejected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("bomb.xml", "x" * 500000)
        with self.assertRaises(ValidationError):
            parse_phones(uploaded=SimpleUploadedFile("phones.xlsx", stream.getvalue()))

    def test_max_rows_limit(self):
        with self.assertRaises(ValidationError):
            parse_phones(multiple="09121234561," * 5001)

    def test_xml_entities_invalid_xml_and_distant_cells_rejected(self):
        original = xlsx([["09121234561"]]).read()
        for value in [
            b'<!DOCTYPE worksheet [<!ENTITY boom "entity">]><worksheet>&boom;</worksheet>',
            b"<worksheet><broken></worksheet>",
            b'<worksheet><sheetData><row><c r="A999999"><v>1</v></c></row></sheetData></worksheet>',
            b'<worksheet><sheetData><row><c r="XFD1"><v>1</v></c></row></sheetData></worksheet>',
        ]:
            stream = io.BytesIO()
            with (
                zipfile.ZipFile(io.BytesIO(original)) as source,
                zipfile.ZipFile(stream, "w") as target,
            ):
                for entry in source.infolist():
                    content = (
                        value
                        if entry.filename == "xl/worksheets/sheet1.xml"
                        else source.read(entry.filename)
                    )
                    target.writestr(entry.filename, content)
            with self.assertRaises(ValidationError):
                parse_phones(uploaded=SimpleUploadedFile("phones.xlsx", stream.getvalue()))

    def test_enrollment_idempotent_and_reactivation(self):
        counts = enroll_phones(self.manager, self.course.pk, [self.learner.phone] * 2)
        self.assertEqual(counts["existing"], 1)
        enrollment = Enrollment.objects.get(course=self.course, user=self.learner)
        revoke_enrollment(self.manager, self.course.pk, enrollment.pk)
        self.assertFalse(eligible_learner(self.learner))
        self.assertEqual(
            enroll_phones(self.manager, self.course.pk, [self.learner.phone])["reactivated"], 1
        )

    def test_import_creates_unusable_password_no_global_grant(self):
        enroll_phones(self.manager, self.course.pk, ["09121234569"])
        user = User.objects.get(phone="+989121234569")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.grants.exists())
        self.assertTrue(eligible_learner(user))

    def test_existing_profile_and_password_unchanged(self):
        self.learner.set_password("ExistingPassword!2030")
        self.learner.save()
        before = self.learner.password
        enroll_phones(self.manager, self.course.pk, [self.learner.phone])
        self.learner.refresh_from_db()
        self.assertEqual(self.learner.password, before)
        self.assertEqual(self.learner.first_name, "Original")

    def test_staff_or_inactive_account_rolls_back_entire_batch(self):
        for user in [self.manager, self.other]:
            if user == self.other:
                user.is_active = False
                user.save()
            with self.assertRaises(ValidationError):
                enroll_phones(self.manager, self.course.pk, ["09121234569", user.phone])
            self.assertFalse(User.objects.filter(phone="+989121234569").exists())

    def test_learner_membership_without_enrollment_denied(self):
        Grant.objects.create(
            user=self.other,
            organization=self.a,
            role=Role.objects.get(name="learner", organization=None),
        )
        self.assertFalse(eligible_learner(self.other))

    def test_draft_archived_inactive_org_or_user_denied(self):
        self.assertTrue(eligible_learner(self.learner))
        for status in ["draft", "archived"]:
            Course.objects.filter(pk=self.course.pk).update(status=status)
            self.assertFalse(eligible_learner(self.learner))
        Course.objects.filter(pk=self.course.pk).update(status="published")
        Organization.objects.filter(pk=self.a.pk).update(is_active=False)
        self.assertFalse(eligible_learner(self.learner))

    def test_anonymous_and_staff_learner_query_empty(self):
        self.assertFalse(learner_enrollments(AnonymousUser()).exists())
        self.assertFalse(learner_enrollments(self.manager).exists())

    def test_course_scoped_manager_cannot_create_or_access_other_course(self):
        Grant.objects.filter(user=self.manager).delete()
        Grant.objects.create(
            user=self.manager,
            organization=self.a,
            role=self.role,
            resource_type="course",
            resource_id=self.course.pk,
        )
        self.assertEqual(list(management_courses(self.manager, self.a)), [self.course])
        with self.assertRaises(PermissionDenied):
            save_course(self.manager, self.a, {"title": "not allowed"})
        with self.assertRaises(PermissionDenied):
            enroll_phones(self.manager, self.draft.pk, [self.other.phone])
        self.assertEqual(self.manager_client().get(self.path()).status_code, 200)
        self.assertEqual(self.client.get(self.path(self.draft)).status_code, 404)
        self.assertEqual(self.client.get("/dashboard/", follow=True).status_code, 200)

    def test_forged_cross_tenant_course_scope_rejected(self):
        with self.assertRaises(ValidationError):
            Grant.objects.create(
                user=self.manager,
                organization=self.a,
                role=self.role,
                resource_type="course",
                resource_id=self.foreign.pk,
            )
        self.assertFalse(
            has_capability(self.manager, "courses.manage", self.a, "course", self.foreign.pk)
        )

    def test_unsafe_bulk_scope_is_denied(self):
        Grant.objects.filter(user=self.manager).update(
            resource_type="course", resource_id=self.foreign.pk
        )
        self.assertFalse(management_courses(self.manager, self.a).exists())
        self.assertFalse(
            has_capability(self.manager, "courses.manage", self.a, "course", self.foreign.pk)
        )

    def test_cross_tenant_endpoints_and_services_denied(self):
        client = self.manager_client()
        self.assertEqual(client.get(self.path(self.foreign)).status_code, 404)
        self.assertEqual(client.get(self.path(self.foreign, "participants/")).status_code, 404)
        with self.assertRaises(PermissionDenied):
            enroll_phones(self.manager, self.foreign.pk, [self.learner.phone])

    def test_no_participant_pii_without_enrollment_permission(self):
        role = Role.objects.create(organization=self.a, name="reader")
        role.capabilities.add("courses.read")
        Grant.objects.filter(user=self.manager).delete()
        Grant.objects.create(user=self.manager, organization=self.a, role=role)
        client = self.manager_client()
        self.assertEqual(client.get(self.path()).status_code, 200)
        self.assertEqual(client.get(self.path(suffix="participants/")).status_code, 404)

    def test_org_user_management_includes_imported_learners_not_foreign(self):
        response = self.manager_client().get(f"/organizations/{self.a.pk}/members/")
        self.assertContains(response, self.learner.phone)
        self.assertNotContains(response, self.other.phone)

    def test_learner_dashboard_and_guessing_foreign_uuid(self):
        client = self.learner_client()
        self.assertContains(client.get("/dashboard/"), "دوره مجاز")
        self.assertNotContains(client.get("/dashboard/"), "Private foreign course")
        self.assertEqual(client.get(f"/my-courses/{self.course.pk}/").status_code, 200)
        self.assertEqual(client.get(f"/my-courses/{self.foreign.pk}/").status_code, 404)
        self.assertEqual(client.get(f"/my-courses/{self.draft.pk}/").status_code, 404)
        self.assertEqual(client.get(self.path()).status_code, 404)

    def test_learner_requires_verified_sms_session(self):
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)
        self.assertEqual(self.client.get(f"/my-courses/{self.course.pk}/").status_code, 302)

    def test_revocation_denies_existing_session(self):
        client = self.learner_client()
        enrollment = Enrollment.objects.get(course=self.course, user=self.learner)
        revoke_enrollment(self.manager, self.course.pk, enrollment.pk)
        self.assertEqual(client.get(f"/my-courses/{self.course.pk}/").status_code, 404)
        self.assertEqual(client.get("/dashboard/").status_code, 302)

    def test_import_errors_leave_no_partial_enrollments(self):
        client = self.manager_client()
        response = client.post(self.path(suffix="participants/"), {"multiple": "09121234569,bad"})
        self.assertContains(response, "هیچ تغییری")
        self.assertFalse(User.objects.filter(phone="+989121234569").exists())

    def test_create_course_and_initial_enrollment_atomically(self):
        client = self.manager_client()
        url = f"/organizations/{self.a.pk}/courses/new/"
        response = client.post(
            url, {"title": "New initial", "status": "published", "single": "09121234569"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Enrollment.objects.filter(
                course__title="New initial", user__phone="+989121234569"
            ).exists()
        )
        response = client.post(
            url, {"title": "Invalid initial", "status": "published", "multiple": "09121234568,bad"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Course.objects.filter(title="Invalid initial").exists())

    def test_valid_upload_and_repeat_does_not_duplicate(self):
        client = self.manager_client()
        for _ in range(2):
            response = client.post(
                self.path(suffix="participants/"), {"uploaded": xlsx([["phone"], ["09121234562"]])}
            )
            self.assertEqual(response.status_code, 302)
        self.assertEqual(Enrollment.objects.filter(course=self.course, user=self.other).count(), 1)

    def test_date_order_validation_and_no_tenant_override(self):
        now = timezone.now()
        form = CourseForm(
            {
                "title": "invalid",
                "status": "published",
                "starts_at": now,
                "ends_at": now - timedelta(hours=1),
            }
        )
        self.assertFalse(form.is_valid())
        with self.assertRaises(ValidationError):
            save_course(self.manager, self.a, {"title": "bad", "starts_at": now, "ends_at": now})
        self.manager_client().post(
            self.path(),
            {
                "title": "Changed",
                "status": "published",
                "organization": str(self.b.pk),
                "created_by": str(self.learner.pk),
            },
        )
        self.course.refresh_from_db()
        self.assertEqual(self.course.organization_id, self.a.pk)
        self.assertEqual(self.course.created_by_id, self.manager.pk)

    def test_csrf_on_course_import_revoke_and_create(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        enrollment = Enrollment.objects.get(course=self.course, user=self.learner)
        for url in [
            self.path(),
            self.path(suffix="participants/"),
            self.path(suffix=f"participants/{enrollment.pk}/revoke/"),
            f"/organizations/{self.a.pk}/courses/new/",
        ]:
            self.assertEqual(client.post(url, {}).status_code, 403)

    def test_revoke_get_not_allowed_and_foreign_enrollment_not_found(self):
        client = self.manager_client()
        enrollment = Enrollment.objects.get(course=self.course, user=self.learner)
        self.assertEqual(
            client.get(self.path(suffix=f"participants/{enrollment.pk}/revoke/")).status_code, 405
        )
        self.assertEqual(
            client.post(self.path(suffix=f"participants/{uuid.uuid4()}/revoke/")).status_code, 404
        )

    def test_xss_escaped_and_ssr_no_external_assets(self):
        Course.objects.filter(pk=self.course.pk).update(title="<script>alert('bad')</script>")
        response = self.manager_client().get(self.path())
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert")
        self.assertContains(response, 'lang="fa" dir="rtl"')
        self.assertNotContains(response, "cdn.")


class ConcurrentEnrollmentTests(TransactionTestCase):
    def test_parallel_import_is_idempotent(self):
        call_command("seed_access", verbosity=0)
        org = Organization.objects.create(name="Parallel", slug="parallel-enrollment")
        actor = User.objects.create_superuser("09121234560", "GoodPassword!2030")
        course = Course.objects.create(
            organization=org, created_by=actor, title="Parallel", status="published"
        )
        barrier, results, errors = threading.Barrier(2), [], []

        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                results.append(enroll_phones(actor, course.pk, ["09121234561"]))
            except Exception as exc:
                errors.append(type(exc).__name__)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertFalse(errors, errors)
        self.assertEqual(Enrollment.objects.filter(course=course).count(), 1)
        self.assertEqual(sum(r["created"] for r in results), 1)
