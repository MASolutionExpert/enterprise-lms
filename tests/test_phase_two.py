import json
import threading
from datetime import timedelta
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from modules.access.models import Grant, Role
from modules.access.policy import has_capability
from modules.access.services import add_member, revoke_grant, save_role
from modules.courses.models import Course, Enrollment
from modules.identity.delivery import deliver_sms
from modules.identity.models import SMSDevice, User
from modules.identity.otp import OTPRateLimited, eligible_learner, request_code, verify_code
from modules.integrations.crypto import decrypt_secret, encrypt_secret
from modules.integrations.forms import SMSConfigForm, WebinarConfigForm
from modules.integrations.models import SMSProvider, WebinarConfig
from modules.integrations.sms import SMSUnavailable, send_code
from modules.organizations.models import Organization

KEY = Fernet.generate_key().decode()
TEST_PROVIDER_KEY = "testprovidercredential12345"


@override_settings(
    SECURE_SSL_REDIRECT=False, ALLOWED_HOSTS=["testserver"], LMS_ENCRYPTION_KEYS=[KEY]
)
class PhaseTwoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.a = Organization.objects.create(name="سازمان الف", slug="a")
        cls.b = Organization.objects.create(name="سازمان ب", slug="b")
        cls.admin = User.objects.create_superuser("09121234560", "GoodPassword!2030")
        cls.manager = User.objects.create_user("09121234561", "GoodPassword!2030", is_staff=True)
        cls.learner = User.objects.create_user("09121234562", first_name="فراگیر")
        cls.manager_role = Role.objects.get(name="organization_admin", organization=None)
        cls.learner_role = Role.objects.get(name="learner", organization=None)
        cls.manager_grant = Grant.objects.create(
            user=cls.manager, organization=cls.a, role=cls.manager_role
        )
        cls.learner_grant = Grant.objects.create(
            user=cls.learner, organization=cls.a, role=cls.learner_role
        )
        cls.course = Course.objects.create(
            organization=cls.a, created_by=cls.manager, title="OTP test course", status="published"
        )
        cls.enrollment = Enrollment.objects.create(
            course=cls.course, user=cls.learner, created_by=cls.manager
        )
        cls.sms = SMSProvider.objects.create(
            api_key_ciphertext=encrypt_secret(TEST_PROVIDER_KEY),
            template="test-template",
            enabled=True,
        )

    def request(self):
        request = RequestFactory().post("/")
        request.session = {}
        return request

    def issue(self, request=None):
        request = request or self.request()
        with patch("modules.identity.otp.async_task"):
            challenge = request_code(request, self.learner.phone)
        device = SMSDevice.objects.get(challenge_id=challenge)
        code = decrypt_secret(device.delivery_ciphertext)
        with patch("modules.identity.delivery.send_code"):
            deliver_sms(device.pk, challenge)
        request.session["otp_challenge"] = challenge
        return request, challenge, code

    def test_secrets_encrypt_and_rotate(self):
        encrypted = encrypt_secret("private-provider-secret")
        self.assertNotIn("private-provider-secret", encrypted)
        self.assertEqual(decrypt_secret(encrypted), "private-provider-secret")
        with override_settings(LMS_ENCRYPTION_KEYS=[Fernet.generate_key().decode(), KEY]):
            self.assertEqual(decrypt_secret(encrypted), "private-provider-secret")
        with override_settings(LMS_ENCRYPTION_KEYS=[]), self.assertRaises(ValidationError):
            encrypt_secret("secret")
        with (
            override_settings(LMS_ENCRYPTION_KEYS=[Fernet.generate_key().decode()]),
            self.assertRaises(ValidationError),
        ):
            decrypt_secret(encrypted)

    def test_sms_enable_requires_key_and_template(self):
        form = SMSConfigForm({"enabled": True, "template": "template"}, instance=SMSProvider())
        self.assertFalse(form.is_valid())

    def test_sms_secret_blank_preserves_existing(self):
        form = SMSConfigForm({"enabled": True, "template": "new-template"}, instance=self.sms)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(decrypt_secret(saved.api_key_ciphertext), TEST_PROVIDER_KEY)

    def test_webinar_requires_public_https(self):
        for value in [
            "http://example.org",
            "https://127.0.0.1",
            "https://user:pass@example.org",
            "https://example.org?token=secret",
        ]:
            form = WebinarConfigForm({"server_url": value}, instance=WebinarConfig())
            self.assertFalse(form.is_valid(), value)

    def test_otp_hashed_not_raw(self):
        request, challenge, code = self.issue()
        device = SMSDevice.objects.get(challenge_id=challenge)
        self.assertNotEqual(device.token_hash, code)
        self.assertNotIn(code, json.dumps(request.session))
        self.assertEqual(device.delivery, "sent")

    def test_queue_contains_ids_not_otp_and_worker_is_idempotent(self):
        from django_q.models import OrmQ
        from django_q.signing import SignedPackage

        request = self.request()
        challenge = request_code(request, self.learner.phone)
        device = SMSDevice.objects.get(challenge_id=challenge)
        code = decrypt_secret(device.delivery_ciphertext)
        task = SignedPackage.loads(OrmQ.objects.latest("id").payload)
        self.assertEqual(task["args"], (device.pk, challenge))
        self.assertIsNone(verify_code(request, challenge, code))
        with patch("modules.identity.delivery.send_code") as sender:
            deliver_sms(device.pk, challenge)
            deliver_sms(device.pk, challenge)
        sender.assert_called_once()
        device.refresh_from_db()
        self.assertEqual(device.delivery_ciphertext, "")
        self.assertIsNotNone(verify_code(request, challenge, code))

    def test_expired_queue_payload_is_cleared_without_sms(self):
        from modules.identity.maintenance import clear_expired_security_state

        challenge = request_code(self.request(), self.learner.phone)
        SMSDevice.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        with patch("modules.identity.delivery.send_code") as sender:
            deliver_sms(SMSDevice.objects.get(challenge_id=challenge).pk, challenge)
        sender.assert_not_called()
        clear_expired_security_state()
        device = SMSDevice.objects.get(challenge_id=challenge)
        self.assertEqual(device.token_hash, "")
        self.assertEqual(device.delivery_ciphertext, "")

    def test_inactive_role_grant_can_be_revoked(self):
        self.learner_role.is_active = False
        self.learner_role.save()
        revoke_grant(self.manager, self.a, self.learner_grant.pk)
        self.learner_grant.refresh_from_db()
        self.assertFalse(self.learner_grant.is_active)

    def test_otp_success_single_use(self):
        request, challenge, code = self.issue()
        device = verify_code(request, challenge, code)
        self.assertIsNotNone(device)
        self.assertIsNone(verify_code(request, challenge, code))
        device.refresh_from_db()
        self.assertEqual(device.token_hash, "")
        self.assertIsNotNone(device.consumed_at)

    def test_otp_expired(self):
        request, challenge, code = self.issue()
        SMSDevice.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(verify_code(request, challenge, code))

    def test_otp_failed_attempt_limit(self):
        request, challenge, code = self.issue()
        with override_settings(OTP_THROTTLE_FACTOR=0):
            for _ in range(5):
                self.assertIsNone(
                    verify_code(request, challenge, "000000" if code != "000000" else "111111")
                )
            self.assertIsNone(verify_code(request, challenge, code))

    def test_otp_exponential_throttle(self):
        request, challenge, code = self.issue()
        verify_code(request, challenge, "000000" if code != "000000" else "111111")
        self.assertIsNone(verify_code(request, challenge, code))

    def test_otp_revoked_enrollment_denied(self):
        request, challenge, code = self.issue()
        Enrollment.objects.filter(pk=self.enrollment.pk).update(is_active=False)
        self.assertIsNone(verify_code(request, challenge, code))

    def test_otp_inactive_org_denied(self):
        request, challenge, code = self.issue()
        Organization.objects.filter(pk=self.a.pk).update(is_active=False)
        self.assertIsNone(verify_code(request, challenge, code))

    def test_staff_never_uses_learner_otp(self):
        self.assertFalse(eligible_learner(self.manager))
        self.assertFalse(eligible_learner(self.admin))

    def test_enrollment_does_not_grant_management_even_with_misconfigured_role(self):
        self.learner_role.capabilities.add("roles.manage")
        self.assertTrue(eligible_learner(self.learner))
        self.assertFalse(has_capability(self.learner, "roles.manage", self.a))

    def test_otp_unknown_number_no_account_created_or_sms(self):
        count = User.objects.count()
        with patch("modules.identity.delivery.send_code") as sender:
            challenge = request_code(self.request(), "+989121234569")
        sender.assert_not_called()
        self.assertIsNotNone(challenge)
        self.assertEqual(User.objects.count(), count)

    def test_otp_cooldown_and_send_rate(self):
        request, first, _ = self.issue()
        with patch("modules.identity.delivery.send_code") as sender:
            self.assertEqual(request_code(request, self.learner.phone), first)
            request_code(request, self.learner.phone)
            with self.assertRaises(OTPRateLimited):
                request_code(request, self.learner.phone)
        sender.assert_not_called()

    def test_sms_failure_invalidates_challenge_without_exception_details(self):
        with patch("modules.identity.otp.async_task"):
            challenge = request_code(self.request(), self.learner.phone)
        device = SMSDevice.objects.get(challenge_id=challenge)
        with patch(
            "modules.identity.delivery.send_code",
            side_effect=SMSUnavailable("secret-provider-detail"),
        ):
            deliver_sms(device.pk, challenge)
        device = SMSDevice.objects.get(challenge_id=challenge)
        self.assertEqual(device.delivery, "failed")
        self.assertEqual(device.token_hash, "")

    def test_sms_unconfigured_blocks_sending(self):
        SMSProvider.objects.update(enabled=False)
        with self.assertRaises(SMSUnavailable):
            request_code(self.request(), self.learner.phone)

    def test_http_adapter_fixed_https_timeout_no_redirects(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {
            "return": {"status": 200},
            "entries": [{"messageid": 123, "status": 10}],
        }
        with patch("modules.integrations.sms.requests.Session") as factory:
            session = factory.return_value.__enter__.return_value
            session.post.return_value = response
            self.assertEqual(
                send_code(self.learner.phone, "123456", (self.sms, "test-only-key")), "123"
            )
            args, kwargs = session.post.call_args
            self.assertTrue(args[0].startswith("https://api.kavenegar.com/"))
            self.assertEqual(kwargs["timeout"], (5, 10))
            self.assertFalse(kwargs["allow_redirects"])
            self.assertFalse(session.trust_env)

    def test_sms_provider_error_sanitized(self):
        import requests

        with patch("modules.integrations.sms.requests.Session") as factory:
            session = factory.return_value.__enter__.return_value
            session.post.side_effect = requests.Timeout("raw-secret-key-in-url")
            with self.assertRaises(SMSUnavailable) as captured:
                send_code(self.learner.phone, "123456", (self.sms, "test-key"))
        self.assertNotIn("raw-secret-key", str(captured.exception))

    def test_learner_frontend_real_login_and_session_rotation(self):
        client = Client(enforce_csrf_checks=True)
        client.get("/")
        csrf = client.cookies["csrftoken"].value
        with patch("modules.identity.otp.async_task"):
            response = client.post("/", {"phone": self.learner.phone, "csrfmiddlewaretoken": csrf})
        self.assertEqual(response.status_code, 302)
        device = SMSDevice.objects.get(challenge_id=client.session["otp_challenge"])
        code = decrypt_secret(device.delivery_ciphertext)
        with patch("modules.identity.delivery.send_code"):
            deliver_sms(device.pk, device.challenge_id)
        self.assertNotIn(code, json.dumps(dict(client.session)))
        client.get("/login/verify/")
        csrf = client.cookies["csrftoken"].value
        response = client.post("/login/verify/", {"code": code, "csrfmiddlewaretoken": csrf})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(client.session["_auth_user_id"]), self.learner.pk)
        self.assertEqual(client.session["auth_method"], "sms")
        self.assertEqual(client.get("/dashboard/").status_code, 200)

    def test_verify_challenge_bound_to_session(self):
        _, _, code = self.issue()
        self.assertEqual(self.client.post("/login/verify/", {"code": code}).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_frontend_csrf_enforced(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/", {"phone": self.learner.phone}).status_code, 403)
        self.assertEqual(
            client.post(
                "/management/login/", {"phone": self.manager.phone, "password": "GoodPassword!2030"}
            ).status_code,
            403,
        )

    def test_modern_login_ssr_no_cdn(self):
        response = self.client.get("/")
        self.assertContains(response, 'lang="fa" dir="rtl"')
        self.assertContains(response, "bootstrap.rtl.min.css")
        self.assertNotContains(response, "cdn.jsdelivr.net")
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])

    def test_frontend_staff_login(self):
        response = self.client.post(
            "/management/login/", {"phone": "۰۹۱۲۱۲۳۴۵۶۱", "password": "GoodPassword!2030"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/dashboard/", follow=True).status_code, 200)

    def test_superadmin_settings_secret_not_rendered(self):
        self.client.force_login(self.admin)
        response = self.client.get("/settings/integrations/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, TEST_PROVIDER_KEY)
        self.assertNotContains(response, self.sms.api_key_ciphertext)

    def test_operator_cannot_access_global_settings(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get("/settings/integrations/").status_code, 403)

    def test_cross_org_portal_denied(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(f"/organizations/{self.b.pk}/members/").status_code, 404)

    def test_members_only_current_org(self):
        other = User.objects.create_user("09121234569", first_name="private-other-organization")
        Grant.objects.create(user=other, organization=self.b, role=self.learner_role)
        self.client.force_login(self.manager)
        self.assertNotContains(
            self.client.get(f"/organizations/{self.a.pk}/members/"), "private-other-organization"
        )

    def test_member_create_learner_no_password(self):
        user = add_member(
            self.manager,
            self.a,
            "+989121234569",
            "نام",
            "خانوادگی",
            self.learner_role,
            "should-not-be-used",
        )
        self.assertFalse(user.has_usable_password())
        self.assertFalse(eligible_learner(user))

    def test_existing_user_global_profile_not_changed(self):
        user = User.objects.create_user("09121234569", first_name="original")
        add_member(
            self.manager, self.a, user.phone, "replacement", "replacement", self.learner_role
        )
        user.refresh_from_db()
        self.assertEqual(user.first_name, "original")

    def test_delegate_above_actor_permissions_rejected(self):
        role = Role.objects.create(organization=self.a, name="escalation")
        role.capabilities.add("integrations.manage")
        with self.assertRaises(PermissionDenied):
            add_member(self.manager, self.a, "+989121234569", "", "", role, "GoodPassword!2030")

    def test_role_creation_subset_and_self_role_protection(self):
        role = save_role(self.manager, self.a, "report-only", ["reports.read"])
        self.assertEqual(role.organization_id, self.a.pk)
        with self.assertRaises(PermissionDenied):
            save_role(self.manager, self.a, "above-scope", ["integrations.manage"])
        self.manager_grant.role = role
        role.capabilities.add("roles.manage")
        self.manager_grant.save()
        with self.assertRaises(PermissionDenied):
            save_role(self.manager, self.a, "self-change", ["roles.manage"], role)

    def test_revoke_other_member_effective_and_self_denied(self):
        revoke_grant(self.manager, self.a, self.learner_grant.pk)
        self.learner_grant.refresh_from_db()
        self.assertFalse(self.learner_grant.is_active)
        self.assertTrue(eligible_learner(self.learner))
        with self.assertRaises(PermissionDenied):
            revoke_grant(self.manager, self.a, self.manager_grant.pk)

    def test_role_csrf_and_forged_capabilities(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            f"/organizations/{self.a.pk}/roles/new/",
            {"name": "forged", "capabilities": ["integrations.manage"]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Role.objects.filter(name="forged").exists())

    def test_xss_escaped_in_organization_name(self):
        self.a.name = '<script>alert("xss")</script>'
        self.a.save()
        self.client.force_login(self.manager)
        response = self.client.get(f"/organizations/{self.a.pk}/")
        self.assertNotContains(response, '<script>alert("xss")</script>')
        self.assertContains(response, "&lt;script&gt;")


@override_settings(LMS_ENCRYPTION_KEYS=[KEY], OTP_THROTTLE_FACTOR=0)
class ConcurrentOTPTests(TransactionTestCase):
    def test_parallel_verification_consumes_once(self):
        call_command("seed_access", verbosity=0)
        org = Organization.objects.create(name="Concurrency test", slug="concurrency")
        learner = User.objects.create_user("09121234569")
        Grant.objects.create(
            user=learner, organization=org, role=Role.objects.get(name="learner", organization=None)
        )
        manager = User.objects.create_superuser("09121234568", "GoodPassword!2030")
        course = Course.objects.create(
            organization=org, created_by=manager, title="Concurrent OTP", status="published"
        )
        Enrollment.objects.create(course=course, user=learner, created_by=manager)
        SMSProvider.objects.create(
            api_key_ciphertext=encrypt_secret("testonlyproviderkey12345"),
            template="test",
            enabled=True,
        )
        request = RequestFactory().post("/")
        request.session = {}
        with patch("modules.identity.otp.async_task"):
            challenge = request_code(request, learner.phone)
        device = SMSDevice.objects.get(challenge_id=challenge)
        code = decrypt_secret(device.delivery_ciphertext)
        with patch("modules.identity.delivery.send_code"):
            deliver_sms(device.pk, challenge)
        barrier = threading.Barrier(2)
        results = []
        errors = []

        def verify():
            close_old_connections()
            try:
                req = RequestFactory().post("/")
                barrier.wait(timeout=10)
                results.append(verify_code(req, challenge, code) is not None)
            except Exception as exc:
                errors.append(type(exc).__name__)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=verify) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        self.assertFalse(errors, errors)
        self.assertEqual(sorted(results), [False, True])
