import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from modules.access.models import Grant, Role
from modules.courses.models import Course, Enrollment
from modules.courses.services import enroll_phones, save_course
from modules.exams.models import Answer, Attempt, Exam, Question
from modules.exams.services import (
    RevisionConflict,
    delete_question,
    finalize_expired_attempts,
    get_attempt,
    publish_exam,
    save_answers,
    save_exam,
    save_question,
    start_attempt,
)
from modules.exams.views import ExamPreview
from modules.identity.models import SMSDevice, User
from modules.organizations.models import Organization


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver"])
class ExamTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.org = Organization.objects.create(name="آزمون", slug="exam-a")
        cls.other_org = Organization.objects.create(name="دیگر", slug="exam-b")
        cls.manager = User.objects.create_user(
            "09121234560", "local-test-only-password", is_staff=True
        )
        cls.learner = User.objects.create_user("09121234561")
        cls.other = User.objects.create_user("09121234562")
        Grant.objects.create(
            user=cls.manager,
            organization=cls.org,
            role=Role.objects.get(name="operator", organization=None),
        )
        cls.course = save_course(
            cls.manager, cls.org, {"title": "دوره آزمون", "status": "published"}
        )
        cls.foreign_course = Course.objects.create(
            organization=cls.other_org, title="خصوصی", created_by=cls.manager, status="published"
        )
        enroll_phones(cls.manager, cls.course.pk, [cls.learner.phone, cls.other.phone])
        cls.exam = save_exam(
            cls.manager,
            cls.course.pk,
            {"title": "آزمون سازمانی", "duration_minutes": 10, "pass_percent": 60},
        )
        cls.q1 = save_question(
            cls.manager,
            cls.exam.pk,
            {"position": 1, "text": "پرسش اول", "kind": "single", "points": 2},
            [{"text": "گزینه الف", "is_correct": True}, {"text": "گزینه ب", "is_correct": False}],
        )
        cls.q2 = save_question(
            cls.manager,
            cls.exam.pk,
            {"position": 2, "text": "پرسش دوم", "kind": "multiple", "points": 3},
            [
                {"text": "گزینه پ", "is_correct": True},
                {"text": "گزینه ت", "is_correct": True},
                {"text": "گزینه ث", "is_correct": False},
            ],
        )
        cls.device = SMSDevice.objects.create(
            user=cls.learner, name="test-only", consumed_at=timezone.now()
        )

    def setUp(self):
        self.learner.is_verified = lambda: True
        self.other.is_verified = lambda: True

    def published(self):
        return publish_exam(self.manager, self.exam.pk)

    def started(self):
        self.published()
        return start_attempt(self.learner, self.exam.pk, self.learner.phone, "شرکت‌کننده آزمون")

    def answers(self, all_correct=True):
        return {
            str(q.pk): [
                str(c.pk)
                for c in q.choices.all()
                if c.is_correct and (all_correct or q.pk == self.q1.pk)
            ]
            for q in (self.q1, self.q2)
        }

    def path(self, exam=None, suffix=""):
        key = exam.pk if exam else self.exam.pk
        return f"/organizations/{self.org.pk}/courses/{self.course.pk}/exams/{key}/{suffix}"

    def learner_client(self, enforce_csrf=False):
        client = Client(enforce_csrf_checks=enforce_csrf)
        client.force_login(self.learner)
        session = client.session
        session["auth_method"] = "sms"
        session["otp_device_id"] = self.device.persistent_id
        session.save()
        return client

    def form_data(self, revision=0):
        data = {"revision": str(revision), "stage": "1"}
        for q in (self.q1, self.q2):
            values = [str(c.pk) for c in q.choices.filter(is_correct=True)]
            data["q_" + q.pk.hex] = values if q.kind == "multiple" else values[0]
        return data

    def test_draft_is_not_available_to_learner_and_cannot_start(self):
        with self.assertRaises(ValidationError):
            start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام")
        self.assertEqual(
            self.learner_client().get(f"/exams/{self.exam.pk}/enter/").status_code, 404
        )

    def test_publish_requires_complete_questions_and_published_course(self):
        empty = save_exam(self.manager, self.course.pk, {"title": "خالی"})
        with self.assertRaises(ValidationError):
            publish_exam(self.manager, empty.pk)
        Course.objects.filter(pk=self.course.pk).update(status="draft")
        with self.assertRaises(ValidationError):
            self.published()

    def test_question_validation_and_foreign_scope_are_atomic(self):
        for choices in (
            [{"text": "الف", "is_correct": False}, {"text": "ب", "is_correct": False}],
            [{"text": "الف", "is_correct": True}, {"text": "الف", "is_correct": False}],
            [{"text": "الف", "is_correct": True}, {"text": "ب", "is_correct": True}],
        ):
            with self.assertRaises(ValidationError):
                save_question(
                    self.manager,
                    self.exam.pk,
                    {"position": 3, "text": "خراب", "kind": "single", "points": 1},
                    choices,
                )
        self.assertEqual(self.exam.questions.count(), 2)
        with self.assertRaises(PermissionDenied):
            save_exam(self.manager, self.foreign_course.pk, {"title": "غیرمجاز"})

    def test_draft_question_edit_replaces_choices_and_delete_works(self):
        old = set(self.q1.choices.values_list("pk", flat=True))
        save_question(
            self.manager,
            self.exam.pk,
            {"position": 1, "text": "جدید", "kind": "single", "points": 4},
            [{"text": "جدید۱", "is_correct": True}, {"text": "جدید۲", "is_correct": False}],
            self.q1.pk,
        )
        self.assertFalse(old & set(self.q1.choices.values_list("pk", flat=True)))
        delete_question(self.manager, self.exam.pk, self.q1.pk)
        self.assertEqual(self.exam.questions.count(), 1)

    def test_published_structure_cannot_be_changed_or_unpublished(self):
        self.published()
        for action in (
            lambda: save_exam(self.manager, self.course.pk, {"title": "تغییر"}, self.exam.pk),
            lambda: delete_question(self.manager, self.exam.pk, self.q1.pk),
            lambda: save_question(
                self.manager,
                self.exam.pk,
                {"position": 3, "text": "جدید", "kind": "single", "points": 1},
                [],
            ),
            lambda: publish_exam(self.manager, self.exam.pk),
        ):
            with self.assertRaises(ValidationError):
                action()

    def test_start_is_idempotent_and_uses_server_deadline_and_name(self):
        attempt = self.started()
        again = start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام دوم")
        self.assertEqual(attempt.pk, again.pk)
        self.assertEqual(again.display_name, "شرکت‌کننده آزمون")
        self.assertEqual(attempt.deadline - attempt.started_at, timedelta(minutes=10))

    def test_phone_spoof_and_unverified_and_revoked_user_cannot_start(self):
        self.published()
        with self.assertRaises(PermissionDenied):
            start_attempt(self.learner, self.exam.pk, self.other.phone, "نام")
        self.learner.is_verified = lambda: False
        with self.assertRaises(PermissionDenied):
            start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام")
        self.learner.is_verified = lambda: True
        Enrollment.objects.filter(user=self.learner).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام")

    def test_deadline_is_capped_by_exam_and_course_end(self):
        close = timezone.now() + timedelta(minutes=2)
        Exam.objects.filter(pk=self.exam.pk).update(closes_at=close)
        Course.objects.filter(pk=self.course.pk).update(ends_at=close - timedelta(seconds=20))
        attempt = self.started()
        self.assertEqual(attempt.deadline, close - timedelta(seconds=20))

    def test_attempt_deadline_is_a_snapshot_not_extended_by_course_edits(self):
        attempt = self.started()
        Course.objects.filter(pk=self.course.pk).update(
            ends_at=timezone.now() + timedelta(days=1),
            starts_at=timezone.now() + timedelta(hours=1),
        )
        saved = save_answers(self.learner, attempt.pk, self.answers(), 0)
        self.assertEqual(saved.deadline, attempt.deadline)
        self.assertEqual(saved.revision, 1)

    def test_future_or_closed_windows_prevent_start(self):
        self.published()
        for update in (
            {"opens_at": timezone.now() + timedelta(hours=1)},
            {"opens_at": None, "closes_at": timezone.now() - timedelta(seconds=1)},
        ):
            Exam.objects.filter(pk=self.exam.pk).update(**update)
            with self.assertRaises(ValidationError):
                start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام")

    def test_atomic_autosave_no_grade_until_submit_and_revision_conflict(self):
        attempt = self.started()
        saved = save_answers(self.learner, attempt.pk, self.answers(), 0)
        self.assertEqual(saved.revision, 1)
        self.assertIsNone(saved.score)
        with self.assertRaises(RevisionConflict):
            save_answers(self.learner, attempt.pk, {}, 0)
        self.assertEqual(Answer.objects.filter(attempt=attempt).count(), 2)
        self.assertEqual(
            set(attempt.answers.get(question=self.q1).selected_ids),
            set(self.answers()[str(self.q1.pk)]),
        )

    def test_cross_question_and_unknown_ids_and_duplicates_are_rejected(self):
        attempt = self.started()
        choice = self.answers()[str(self.q1.pk)][0]
        for payload in (
            {str(self.q2.pk): [choice]},
            {str(uuid.uuid4()): [choice]},
            {str(self.q1.pk): [choice, choice]},
            {str(self.q1.pk): [True]},
            {str(self.q1.pk): [str(c.pk) for c in self.q1.choices.all()]},
            [],
        ):
            with self.assertRaises(ValidationError):
                save_answers(self.learner, attempt.pk, payload, 0)
        self.assertEqual(attempt.answers.count(), 0)

    def test_full_and_partial_set_scoring_and_idempotent_submission(self):
        attempt = self.started()
        answers = self.answers()
        answers[str(self.q2.pk)] = answers[str(self.q2.pk)][:1]
        result = save_answers(self.learner, attempt.pk, answers, 0, submit=True)
        self.assertEqual(result.score, 2)
        self.assertEqual(result.percent, Decimal("40.00"))
        self.assertFalse(result.passed)
        again = save_answers(self.learner, attempt.pk, self.answers(), 1, submit=True)
        self.assertEqual(again.score, 2)
        self.assertEqual(again.finished_at, result.finished_at)

    def test_all_correct_and_unanswered_scores(self):
        attempt = self.started()
        result = save_answers(self.learner, attempt.pk, self.answers(), 0, submit=True)
        self.assertEqual(result.percent, Decimal("100.00"))
        self.assertTrue(result.passed)
        other = start_attempt(self.other, self.exam.pk, self.other.phone, "دیگر")
        zero = save_answers(self.other, other.pk, {}, 0, submit=True)
        self.assertEqual(zero.score, 0)

    def test_expiry_grades_only_saved_data_and_cannot_extend_time(self):
        attempt = self.started()
        saved = save_answers(self.learner, attempt.pk, self.answers(False), 0)
        with patch(
            "modules.exams.services.timezone.now",
            return_value=attempt.deadline + timedelta(seconds=1),
        ):
            result = save_answers(
                self.learner, attempt.pk, self.answers(), saved.revision, submit=True
            )
        self.assertEqual(result.status, "expired")
        self.assertEqual(result.score, 2)
        self.assertEqual(result.finished_at, attempt.deadline)

    def test_background_expiry_is_idempotent_without_browser(self):
        attempt = self.started()
        with patch(
            "modules.exams.services.timezone.now",
            return_value=attempt.deadline + timedelta(seconds=1),
        ):
            self.assertEqual(finalize_expired_attempts(), 1)
            self.assertEqual(finalize_expired_attempts(), 0)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "expired")
        self.assertEqual(attempt.score, 0)

    def test_archive_refuses_active_attempt_and_blocks_new_starts(self):
        attempt = self.started()
        with self.assertRaises(ValidationError):
            publish_exam(self.manager, self.exam.pk, archive=True)
        save_answers(self.learner, attempt.pk, {}, 0, submit=True)
        publish_exam(self.manager, self.exam.pk, archive=True)
        with self.assertRaises(ValidationError):
            start_attempt(self.other, self.exam.pk, self.other.phone, "دیگر")
        self.assertEqual(get_attempt(self.learner, attempt.pk).status, "submitted")

    def test_revoked_or_inactive_user_loses_save_and_result_access(self):
        attempt = self.started()
        User.objects.filter(pk=self.learner.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            save_answers(self.learner, attempt.pk, self.answers(), 0)
        User.objects.filter(pk=self.learner.pk).update(is_active=True)
        Enrollment.objects.filter(user=self.learner).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            get_attempt(self.learner, attempt.pk)

    def test_database_constraints_and_unique_attempt(self):
        attempt = self.started()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.create(
                exam=self.exam,
                user=self.learner,
                display_name="دوباره",
                started_at=attempt.started_at,
                deadline=attempt.deadline,
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.filter(pk=attempt.pk).update(status="submitted")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Question.objects.filter(pk=self.q1.pk).update(points=0)

    def test_scoped_exam_role_discovers_only_its_course_without_enrollment_pii(self):
        Grant.objects.filter(user=self.manager).delete()
        role = Role.objects.create(name="فقط آزمون", organization=self.org)
        role.capabilities.set(["exams.manage"])
        Grant.objects.create(
            user=self.manager,
            organization=self.org,
            role=role,
            resource_type="course",
            resource_id=self.course.pk,
        )
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(self.path()).status_code, 200)
        self.assertEqual(
            self.client.get(
                f"/organizations/{self.org.pk}/courses/{self.course.pk}/participants/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/organizations/{self.other_org.pk}/courses/{self.foreign_course.pk}/exams/"
            ).status_code,
            404,
        )

    def test_learner_form_never_contains_answer_key_or_grade(self):
        attempt = self.started()
        response = self.learner_client().get(f"/exam-attempts/{attempt.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "is_correct")
        self.assertNotContains(response, "درست · فقط مدیریت")
        self.assertNotContains(response, "exam-result-score")
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertIn("no-store", response["Cache-Control"])

    def test_formtools_preview_and_final_grade_are_real_and_no_js_required(self):
        attempt = self.started()
        client = self.learner_client()
        data = self.form_data()
        preview = client.post(f"/exam-attempts/{attempt.pk}/", data)
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "گزینه الف")
        self.assertIsNone(Attempt.objects.get(pk=attempt.pk).score)
        data["stage"], data[preview.context["hash_field"]] = "2", preview.context["hash_value"]
        result = client.post(f"/exam-attempts/{attempt.pk}/", data)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(Attempt.objects.get(pk=attempt.pk).score, 5)
        page = client.get(result["Location"])
        self.assertContains(page, "100")
        self.assertNotContains(page, "is_correct")

    def test_modified_preview_hash_cannot_submit(self):
        attempt = self.started()
        client = self.learner_client()
        data = self.form_data()
        preview = client.post(f"/exam-attempts/{attempt.pk}/", data)
        data.update(stage="2", hash=preview.context["hash_value"])
        data["q_" + self.q1.pk.hex] = str(self.q1.choices.get(is_correct=False).pk)
        response = client.post(f"/exam-attempts/{attempt.pk}/", data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Attempt.objects.get(pk=attempt.pk).status, "active")

    def test_preview_signature_binds_user_and_attempt(self):
        attempt = self.started()
        other_attempt = start_attempt(self.other, self.exam.pk, self.other.phone, "دیگر")
        first, second = ExamPreview(attempt), ExamPreview(other_attempt)
        form = first.form(self.form_data())
        self.assertTrue(form.is_valid())
        request = type("Request", (), {"user": self.learner})()
        self.assertNotEqual(first.security_hash(request, form), second.security_hash(request, form))

    def test_autosave_http_validation_csrf_and_no_grade_or_admin_input(self):
        attempt = self.started()
        url = f"/exam-attempts/{attempt.pk}/save/"
        client = self.learner_client()
        response = client.post(
            url,
            json.dumps({"answers": self.answers(), "revision": 0, "score": 100, "is_admin": True}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("score", response.json())
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(
            self.learner_client(True).post(url, "{}", content_type="application/json").status_code,
            403,
        )
        self.assertEqual(
            client.post(url, "not-json", content_type="application/json").status_code, 400
        )
        self.assertEqual(
            client.post(url, "x" * 65537, content_type="application/json").status_code, 413
        )
        self.assertEqual(
            client.post(
                url, json.dumps({"answers": {}, "revision": 0}), content_type="application/json"
            ).status_code,
            409,
        )

    def test_attempt_idor_password_only_and_management_csrf(self):
        attempt = self.started()
        client = self.learner_client()
        client.force_login(self.other)
        self.assertEqual(client.get(f"/exam-attempts/{attempt.pk}/").status_code, 403)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(f"/exam-attempts/{attempt.pk}/").status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.manager)
        self.assertEqual(protected.post(self.path(suffix="actions/publish/")).status_code, 403)
        self.assertEqual(self.client.get(self.path(suffix="actions/publish/")).status_code, 405)

    def test_enter_post_checks_verified_phone_and_start_is_not_get(self):
        self.published()
        client = self.learner_client()
        self.assertEqual(client.get(f"/exams/{self.exam.pk}/enter/").status_code, 200)
        self.assertFalse(self.exam.attempts.exists())
        self.assertEqual(
            client.post(
                f"/exams/{self.exam.pk}/enter/", {"phone": self.other.phone, "display_name": "نام"}
            ).status_code,
            403,
        )

    def test_rate_limit_blocks_autosave_and_stale_preview_returns_conflict(self):
        attempt = self.started()
        client = self.learner_client()
        with patch("modules.exams.views.allow_attempt", return_value=False):
            self.assertEqual(
                client.post(
                    f"/exam-attempts/{attempt.pk}/save/", "{}", content_type="application/json"
                ).status_code,
                429,
            )
        save_answers(self.learner, attempt.pk, self.answers(), 0)
        self.assertEqual(
            client.post(f"/exam-attempts/{attempt.pk}/", self.form_data(0)).status_code, 409
        )

    def test_real_builder_post_formset_persists_choices_and_correct_flags(self):
        self.client.force_login(self.manager)
        payload = {
            "position": 3,
            "text": "پرسش واقعی",
            "kind": "single",
            "points": 5,
            "choices-TOTAL_FORMS": "2",
            "choices-INITIAL_FORMS": "0",
            "choices-MIN_NUM_FORMS": "2",
            "choices-MAX_NUM_FORMS": "8",
            "choices-0-text": "اول",
            "choices-0-is_correct": "on",
            "choices-1-text": "دوم",
        }
        response = self.client.post(self.path(suffix="questions/new/"), payload)
        self.assertEqual(response.status_code, 302)
        question = self.exam.questions.get(position=3)
        self.assertEqual(question.choices.filter(is_correct=True).count(), 1)

    def test_new_draft_has_no_unstored_actions_and_published_editor_is_locked(self):
        self.client.force_login(self.manager)
        page = self.client.get(f"/organizations/{self.org.pk}/courses/{self.course.pk}/exams/")
        self.assertContains(page, "ذخیره پیش‌نویس آزمون")
        self.assertNotContains(page, "انتشار و قفل ساختار آزمون")
        self.assertNotContains(page, "افزودن سؤال")
        self.published()
        self.assertEqual(self.client.get(self.path(suffix="questions/new/")).status_code, 403)


class ExamConcurrencyTests(TransactionTestCase):
    def setUp(self):
        call_command("seed_access", verbosity=0)
        self.root = User.objects.create_superuser("09121234569", "local-test-only-password")
        self.org = Organization.objects.create(name="هم‌زمان", slug="exam-concurrent")
        self.course = save_course(self.root, self.org, {"title": "هم‌زمان", "status": "published"})
        self.learner = User.objects.create_user("09121234561")
        enroll_phones(self.root, self.course.pk, [self.learner.phone])
        self.exam = save_exam(self.root, self.course.pk, {"title": "آزمون"})
        self.question = save_question(
            self.root,
            self.exam.pk,
            {"position": 1, "text": "هم‌زمان", "kind": "single", "points": 1},
            [{"text": "درست", "is_correct": True}, {"text": "غلط", "is_correct": False}],
        )
        publish_exam(self.root, self.exam.pk)

    def in_thread(self, action):
        close_old_connections()
        try:
            actor = User.objects.get(pk=self.learner.pk)
            actor.is_verified = lambda: True
            return action(actor)
        finally:
            connections.close_all()

    def test_concurrent_start_returns_exactly_one_attempt(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    self.in_thread, lambda u: start_attempt(u, self.exam.pk, u.phone, "نام").pk
                )
                for _ in range(2)
            ]
            ids = [f.result(timeout=15) for f in futures]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(Attempt.objects.count(), 1)

    def test_concurrent_autosave_cannot_overwrite_newer_revision(self):
        self.learner.is_verified = lambda: True
        attempt = start_attempt(self.learner, self.exam.pk, self.learner.phone, "نام")
        payload = {str(self.question.pk): [str(self.question.choices.get(is_correct=True).pk)]}

        def save(actor):
            try:
                return save_answers(actor, attempt.pk, payload, 0).revision
            except RevisionConflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [
                f.result(timeout=15) for f in [pool.submit(self.in_thread, save) for _ in range(2)]
            ]
        self.assertCountEqual(results, [1, "conflict"])
