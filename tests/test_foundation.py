import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from modules.access.models import Capability, Grant, Role
from modules.access.policy import has_capability
from modules.audit.models import AuditEvent
from modules.courses.models import Course
from modules.identity.models import LoginWindow, User
from modules.identity.phones import normalize_phone
from modules.identity.throttle import allow_attempt
from modules.organizations.models import Organization


@override_settings(SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver"])
class FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.a = Organization.objects.create(name="سازمان الف", slug="org-a")
        cls.b = Organization.objects.create(name="سازمان ب", slug="org-b")
        cls.user = User.objects.create_user("09121234567", "StrongPassword!2030", is_staff=True)
        cls.superuser = User.objects.create_superuser("09121234568", "StrongPassword!2030")
        cls.operator = Role.objects.get(name="operator", organization=None)
        cls.grant = Grant.objects.create(user=cls.user, organization=cls.a, role=cls.operator)

    def test_phone_persian_arabic_and_international(self):
        for value in ["۰۹۱۲۱۲۳۴۵۶۷", "٠٩١٢١٢٣٤٥٦٧", "09121234567", "+98 912 123 4567"]:
            self.assertEqual(normalize_phone(value), "+989121234567")

    def test_phone_invalid(self):
        for value in ["abc", "123", None, 9121234567, "09121234567 ext 12"]:
            with self.assertRaises(ValidationError):
                normalize_phone(value)

    def test_phone_unique_after_normalization(self):
        with transaction.atomic(), self.assertRaises(IntegrityError):
            User.objects.create_user("۰۹۱۲۱۲۳۴۵۶۷")

    def test_learner_has_unusable_password(self):
        user = User.objects.create_user("09121234569")
        self.assertFalse(user.has_usable_password())

    def test_superadmin_creation_requires_safe_flags(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser("09121234569", "x", is_staff=False)

    def test_scope_isolation(self):
        self.assertTrue(has_capability(self.user, "courses.manage", self.a))
        self.assertFalse(has_capability(self.user, "courses.manage", self.b))

    def test_unknown_permission_denied_even_superadmin(self):
        self.assertFalse(has_capability(self.superuser, "missing.permission", self.a))

    def test_anonymous_denied(self):
        self.assertFalse(has_capability(AnonymousUser(), "courses.manage", self.a))

    def test_inactive_user_denied(self):
        self.user.is_active = False
        self.assertFalse(has_capability(self.user, "courses.manage", self.a))

    def test_inactive_org_denied_even_superadmin(self):
        self.a.is_active = False
        self.assertFalse(has_capability(self.superuser, "courses.manage", self.a))

    def test_inactive_role_denied(self):
        self.operator.is_active = False
        self.operator.save()
        self.assertFalse(has_capability(self.user, "courses.manage", self.a))

    def test_inactive_grant_denied(self):
        self.grant.is_active = False
        self.grant.save()
        self.assertFalse(has_capability(self.user, "courses.manage", self.a))

    def test_cross_org_role_rejected(self):
        role = Role.objects.create(name="custom", organization=self.b)
        with self.assertRaises(ValidationError):
            Grant.objects.create(user=self.user, organization=self.a, role=role)

    def test_defense_against_unsafe_bulk_cross_org_role(self):
        role = Role.objects.create(name="custom", organization=self.b)
        role.capabilities.add("courses.manage")
        Grant.objects.filter(pk=self.grant.pk).update(role=role)
        self.assertFalse(has_capability(self.user, "courses.manage", self.a))

    def test_course_scoped_grant(self):
        self.grant.delete()
        course = Course.objects.create(organization=self.a, created_by=self.user, title="Scoped").pk
        Grant.objects.create(
            user=self.user,
            organization=self.a,
            role=self.operator,
            resource_type="course",
            resource_id=course,
        )
        self.assertTrue(has_capability(self.user, "courses.manage", self.a, "course", course))
        self.assertFalse(has_capability(self.user, "courses.manage", self.a))
        self.assertFalse(
            has_capability(self.user, "courses.manage", self.a, "course", uuid.uuid4())
        )

    def test_invalid_scope_denied(self):
        self.assertFalse(has_capability(self.superuser, "courses.manage", self.a, "other"))
        with self.assertRaises(ValidationError):
            Grant.objects.create(
                user=self.user, organization=self.a, role=self.operator, resource_type="course"
            )

    def test_duplicate_grants_rejected(self):
        with self.assertRaises(ValidationError):
            Grant.objects.create(user=self.user, organization=self.a, role=self.operator)

    def test_capability_catalog_seed_is_idempotent(self):
        count = Capability.objects.count()
        self.operator.capabilities.remove("courses.manage")
        call_command("seed_access", verbosity=0)
        self.assertEqual(Capability.objects.count(), count)
        self.assertFalse(self.operator.capabilities.filter(pk="courses.manage").exists())

    def test_org_api_requires_auth_and_scope(self):
        url = f"/api/v1/organizations/{self.a.pk}/context/"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/v1/organizations/{self.b.pk}/context/").status_code, 403
        )

    def test_superadmin_global_access(self):
        self.assertTrue(has_capability(self.superuser, "organization.read", self.b))

    def test_operator_cannot_enter_global_admin(self):
        self.client.force_login(self.user)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response.url)

    def test_superadmin_can_enter_admin(self):
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_admin_create_user_form(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            "/admin/identity/user/add/",
            {
                "phone": "۰۹۱۲۱۲۳۴۵۶۹",
                "password1": "Different!StrongPwd2031",
                "password2": "Different!StrongPwd2031",
                "_save": "Save",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(phone="+989121234569").exists())
        self.assertTrue(
            AuditEvent.objects.filter(action="created", target_type="identity.user").exists()
        )

    def test_audit_admin_read_only(self):
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get("/admin/audit/auditevent/add/").status_code, 403)

    def test_login_csrf_enforced(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            "/api/v1/auth/management/login/",
            data=json.dumps({"phone": self.user.phone, "password": "StrongPassword!2030"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_real_management_login_with_csrf_and_logout(self):
        client = Client(enforce_csrf_checks=True)
        csrf_token = client.get("/api/v1/auth/csrf/").json()["csrfToken"]
        response = client.post(
            "/api/v1/auth/management/login/",
            data=json.dumps({"phone": self.user.phone, "password": "StrongPassword!2030"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get("/api/v1/me/").status_code, 200)
        self.assertTrue(
            AuditEvent.objects.filter(action="management_login", actor=self.user).exists()
        )
        new_csrf = client.get("/api/v1/auth/csrf/").json()["csrfToken"]
        self.assertEqual(
            client.post("/api/v1/auth/logout/", HTTP_X_CSRFTOKEN=new_csrf).status_code, 200
        )
        self.assertEqual(client.get("/api/v1/me/").status_code, 403)

    def test_password_login_does_not_allow_learner(self):
        learner = User.objects.create_user("09121234569", "StrongPassword!2030")
        response = self.client.post(
            "/api/v1/auth/management/login/",
            data=json.dumps({"phone": learner.phone, "password": "StrongPassword!2030"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)

    def test_login_malformed_input(self):
        for body in ["[]", "null", "{", b"\xff"]:
            response = self.client.post(
                "/api/v1/auth/management/login/", data=body, content_type="application/json"
            )
            self.assertEqual(response.status_code, 400)

    def test_throttle_and_expiration(self):
        self.assertTrue(allow_attempt("account", 2))
        self.assertTrue(allow_attempt("account", 2))
        self.assertFalse(allow_attempt("account", 2))
        LoginWindow.objects.update(started_at=timezone.now() - timedelta(minutes=16))
        self.assertTrue(allow_attempt("account", 2))

    def test_admin_login_throttled(self):
        for _ in range(10):
            self.client.post("/admin/login/", {"username": "invalid", "password": "incorrect"})
        self.assertEqual(
            self.client.post(
                "/admin/login/", {"username": "invalid", "password": "incorrect"}
            ).status_code,
            429,
        )

    def test_health_checks_actual_database(self):
        self.assertEqual(self.client.get("/health/").json()["status"], "ok")
        with patch("modules.identity.views.connection.cursor", side_effect=RuntimeError):
            self.assertEqual(self.client.get("/health/").status_code, 503)
