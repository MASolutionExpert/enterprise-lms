import base64
import hashlib
import hmac
import json
import ssl
import tempfile
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

import jwt
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from modules.access.models import Grant, Role
from modules.courses.models import Course, Enrollment
from modules.courses.services import enroll_phones, save_course
from modules.identity.models import SMSDevice, User
from modules.integrations.crypto import decrypt_secret, encrypt_secret
from modules.integrations.forms import WebinarConfigForm
from modules.integrations.models import WebinarConfig
from modules.organizations.models import Organization
from modules.webinars.client import PlugNMeetClient, WebinarUnavailable
from modules.webinars.models import Webinar, WebinarEvent, WebinarParticipant
from modules.webinars.services import join_session, open_session, refresh_session, save_webinar
from modules.webinars.webhooks import InvalidWebhook, receive_event

KEY = "test-only-plugnmeet-api-key"
SECRET = "test-only-plugnmeet-secret-key-not-for-production-extended-to-sixty-four-bytes"
TOKEN = "test-only-issued-join-token-not-for-production"


@override_settings(
    SECURE_SSL_REDIRECT=False,
    ALLOWED_HOSTS=["testserver"],
    PUBLIC_DOMAIN="lms.example.org",
    LMS_ENCRYPTION_KEYS=[Fernet.generate_key().decode()],
)
class WebinarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_access", verbosity=0)
        cls.org = Organization.objects.create(name="الف", slug="webinar-a")
        cls.foreign_org = Organization.objects.create(name="ب", slug="webinar-b")
        cls.manager = User.objects.create_user("09121234560", "GoodPassword!2030", is_staff=True)
        cls.root = User.objects.create_superuser("09121234569", "GoodPassword!2030")
        cls.learner = User.objects.create_user("09121234561")
        cls.other = User.objects.create_user("09121234562")
        Grant.objects.create(
            user=cls.manager,
            organization=cls.org,
            role=Role.objects.get(name="operator", organization=None),
        )
        cls.course = save_course(
            cls.manager, cls.org, {"title": "کلاس سازمانی", "status": "published"}
        )
        cls.foreign = Course.objects.create(
            organization=cls.foreign_org,
            created_by=cls.manager,
            title="Private",
            status="published",
        )
        enroll_phones(cls.manager, cls.course.pk, [cls.learner.phone])
        cls.webinar = save_webinar(cls.manager, cls.course.pk, {"enabled": True})
        cls.config = WebinarConfig.objects.create(
            server_url="https://meet.example.org/auth",
            client_url="https://client.example.org/conference/",
            api_key_ciphertext=encrypt_secret(KEY),
            api_secret_ciphertext=encrypt_secret(SECRET),
            enabled=True,
        )
        cls.device = SMSDevice.objects.create(
            user=cls.learner, name="test-only", consumed_at=timezone.now()
        )

    def setUp(self):
        self.learner.is_verified = lambda: True

    def fake_call(self, method, payload):
        if method == "/room/create":
            return {
                "status": True,
                "room_info": {"room_id": payload["room_id"], "sid": "RM_contract"},
            }
        if method == "/room/getJoinToken":
            return {"status": True, "token": TOKEN}
        if method == "/room/isRoomActive":
            return {"status": True, "is_active": False}
        if method == "/room/end":
            return {"status": True}
        raise AssertionError(method)

    def active_session(self):
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            return open_session(self.manager, self.course.pk)

    def path(self, suffix=""):
        return f"/organizations/{self.org.pk}/courses/{self.course.pk}/webinar/{suffix}"

    def learner_client(self, enforce_csrf=False):
        client = Client(enforce_csrf_checks=enforce_csrf)
        client.force_login(self.learner)
        session = client.session
        session["otp_device_id"] = self.device.persistent_id
        session["auth_method"] = "sms"
        session.save()
        return client

    def signed_event(self, session, kind="session_ended", event_id="EV_test", **extra):
        body = json.dumps(
            {
                "id": event_id,
                "event": kind,
                "created_at": str(int(timezone.now().timestamp())),
                "room": {"room_id": session.room_id, "sid": session.external_sid},
                **extra,
            }
        ).encode()
        now = int(timezone.now().timestamp())
        claims = {
            "iss": KEY,
            "nbf": now - 2,
            "exp": now + 300,
            "sha256": base64.b64encode(hashlib.sha256(body).digest()).decode(),
        }
        return body, jwt.encode(claims, SECRET, algorithm="HS256"), claims

    def test_open_creates_real_request_contract_and_idempotent_session(self):
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            first = open_session(self.manager, self.course.pk)
            second = open_session(self.manager, self.course.pk)
        self.assertEqual(first.pk, second.pk)
        factory.return_value.call.assert_called_once()
        payload = factory.return_value.call.call_args.args[1]
        self.assertEqual(payload["metadata"]["room_title"], self.course.title)
        self.assertFalse(payload["metadata"]["room_features"]["auto_gen_user_id"])
        self.assertFalse(payload["metadata"]["room_features"]["recording_features"]["is_allow"])
        self.assertEqual(
            payload["metadata"]["webhook_url"],
            "https://lms.example.org/integrations/plugnmeet/webhook/",
        )
        self.assertEqual(first.state, "active")
        self.assertNotIn(SECRET, first.api_secret_ciphertext)

    def test_timeout_remains_uncertain_and_does_not_blindly_create_again(self):
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = WebinarUnavailable
            first = open_session(self.manager, self.course.pk)
            second = open_session(self.manager, self.course.pk)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.state, "uncertain")
        factory.return_value.call.assert_called_once()

    def test_status_recovery_and_new_session_get_different_room_id(self):
        first = self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            ended = refresh_session(self.manager, self.course.pk)
            second = open_session(self.manager, self.course.pk)
        self.assertEqual(ended.state, "ended")
        self.assertNotEqual(first.room_id, second.room_id)

    def test_refresh_cannot_accept_a_changed_provider_sid(self):
        session = self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = [
                {"status": True, "is_active": True},
                {
                    "status": True,
                    "room": {"room_info": {"room_id": session.room_id, "sid": "RM_wrong"}},
                },
            ]
            refreshed = refresh_session(self.manager, self.course.pk)
        self.assertEqual(refreshed.state, "uncertain")

    def test_end_timeout_preserves_unknown_state_not_fake_success(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = WebinarUnavailable
            session = refresh_session(self.manager, self.course.pk, end=True)
        self.assertEqual(session.state, "uncertain")
        self.assertIsNone(session.ended_at)

    def test_malformed_provider_room_becomes_uncertain(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = [
                {"status": True, "is_active": True},
                {"status": True, "room": []},
            ]
            session = refresh_session(self.manager, self.course.pk)
        self.assertEqual(session.state, "uncertain")

    def test_real_https_transport_validates_hostname_and_exact_signed_body(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.path, self.headers, body))
                payload = b'{"status":true,"is_active":false}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "meet.example.org")])
        now = timezone.now()
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("meet.example.org")]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256())
        )
        with tempfile.TemporaryDirectory() as directory:
            cert_path, key_path = Path(directory) / "cert.pem", Path(directory) / "key.pem"
            cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
            key_path.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert_path, key_path)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self.config.server_url = f"https://meet.example.org:{server.server_port}"
                with (
                    patch("modules.webinars.client.public_address", return_value="127.0.0.1"),
                    patch("modules.webinars.client.certifi.where", return_value=str(cert_path)),
                ):
                    result = PlugNMeetClient(self.config).call(
                        "/room/isRoomActive", {"room_id": "کلاس"}
                    )
                    self.assertFalse(result["is_active"])
                    self.config.server_url = f"https://wrong.example.org:{server.server_port}"
                    with self.assertRaises(WebinarUnavailable):
                        PlugNMeetClient(self.config).call("/room/isRoomActive", {"room_id": "x"})
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
        self.assertEqual(len(received), 1)
        path, headers, body = received[0]
        self.assertEqual(path, "/auth/room/isRoomActive")
        self.assertEqual(json.loads(body), {"room_id": "کلاس"})
        self.assertEqual(headers["API-KEY"], KEY)
        self.assertEqual(
            headers["HASH-SIGNATURE"], hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        )

    def test_learner_token_is_not_admin_and_identity_is_not_phone(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            url = join_session(self.learner, self.course.pk)
        info = factory.return_value.call.call_args.args[1]["user_info"]
        self.assertFalse(info["is_admin"])
        self.assertNotIn(self.learner.phone, json.dumps(info))
        self.assertTrue(info["user_id"].startswith("lms-"))
        self.assertEqual(url, self.config.client_url + "?access_token=" + TOKEN)
        self.assertNotIn(TOKEN, str(WebinarParticipant.objects.values().first()))

    def test_moderator_requires_webinar_permission_and_has_admin_token(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            join_session(self.manager, self.course.pk, moderator=True)
        self.assertTrue(factory.return_value.call.call_args.args[1]["user_info"]["is_admin"])
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            with self.assertRaises(PermissionDenied):
                join_session(self.learner, self.course.pk, moderator=True)
            factory.assert_not_called()

    def test_join_denies_unverified_inactive_revoked_and_foreign_before_network(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            self.learner.is_verified = lambda: False
            with self.assertRaises(PermissionDenied):
                join_session(self.learner, self.course.pk)
            self.learner.is_verified = lambda: True
            with self.assertRaises(PermissionDenied):
                join_session(self.learner, self.foreign.pk)
            Enrollment.objects.filter(user=self.learner).update(is_active=False)
            with self.assertRaises(PermissionDenied):
                join_session(self.learner, self.course.pk)
            factory.assert_not_called()

    def test_future_and_finished_course_and_disabled_webinar_deny_join(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            Course.objects.filter(pk=self.course.pk).update(
                starts_at=timezone.now() + timedelta(hours=1)
            )
            with self.assertRaises(ValidationError):
                join_session(self.learner, self.course.pk)
            Course.objects.filter(pk=self.course.pk).update(
                starts_at=None, ends_at=timezone.now() - timedelta(seconds=1)
            )
            with self.assertRaises(ValidationError):
                join_session(self.learner, self.course.pk)
            Course.objects.filter(pk=self.course.pk).update(ends_at=None)
            Webinar.objects.filter(pk=self.webinar.pk).update(enabled=False)
            with self.assertRaises(ValidationError):
                join_session(self.learner, self.course.pk)
            factory.assert_not_called()

    def test_permission_is_rechecked_after_network_returns_token(self):
        self.active_session()

        def revoke(method, payload):
            Enrollment.objects.filter(user=self.learner).update(is_active=False)
            return self.fake_call(method, payload)

        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = revoke
            with self.assertRaises(PermissionDenied):
                join_session(self.learner, self.course.pk)

    def test_one_open_session_constraint_and_capacity_validation(self):
        session = self.active_session()
        with self.assertRaises(IntegrityError), transaction.atomic():
            session.pk = None
            session.room_id = "other-room"
            session.save(force_insert=True)
        with self.assertRaises(ValidationError):
            save_webinar(self.manager, self.course.pk, {"capacity": 0})

    def test_webinar_only_course_scoped_role_can_use_panel_not_participant_pii(self):
        Grant.objects.filter(user=self.manager).delete()
        role = Role.objects.create(name="moderator-only", organization=self.org)
        role.capabilities.set(["webinars.manage"])
        Grant.objects.create(
            user=self.manager,
            organization=self.org,
            role=role,
            resource_type="course",
            resource_id=self.course.pk,
        )
        self.client.force_login(self.manager)
        response = self.client.get(self.path())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertEqual(
            self.client.get(
                f"/organizations/{self.org.pk}/courses/{self.course.pk}/participants/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/organizations/{self.foreign_org.pk}/courses/{self.foreign.pk}/webinar/"
            ).status_code,
            404,
        )

    def test_learner_post_redirect_is_no_store_and_ignores_admin_input(self):
        self.active_session()
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            factory.return_value.call.side_effect = self.fake_call
            response = self.learner_client().post(
                f"/my-courses/{self.course.pk}/webinar/join/", {"is_admin": "true"}
            )
        self.assertEqual(response.status_code, 303)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertFalse(factory.return_value.call.call_args.args[1]["user_info"]["is_admin"])

    def test_get_and_csrf_do_not_issue_tokens(self):
        self.active_session()
        client = self.learner_client(enforce_csrf=True)
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            self.assertEqual(
                client.get(f"/my-courses/{self.course.pk}/webinar/join/").status_code, 405
            )
            self.assertEqual(
                client.post(f"/my-courses/{self.course.pk}/webinar/join/").status_code, 403
            )
            factory.assert_not_called()

    def test_rate_limit_blocks_join_without_network(self):
        self.active_session()
        with (
            patch("modules.webinars.views.allow_attempt", return_value=False),
            patch("modules.webinars.services.PlugNMeetClient") as factory,
        ):
            self.assertEqual(
                self.learner_client()
                .post(f"/my-courses/{self.course.pk}/webinar/join/")
                .status_code,
                429,
            )
            factory.assert_not_called()

    def test_api_signature_covers_exact_utf8_body_and_pins_public_ip_tls_host(self):
        client = PlugNMeetClient(self.config)
        response = Mock(status=200, headers={})
        response.read.return_value = b'{"status":true,"is_active":false}'
        with (
            patch(
                "modules.webinars.client.socket.getaddrinfo",
                return_value=[(None, None, None, None, ("8.8.8.8", 443))],
            ),
            patch("modules.webinars.client.urllib3.HTTPSConnectionPool") as pool,
        ):
            pool.return_value.urlopen.return_value = response
            client.call("/room/isRoomActive", {"room_id": "کلاس"})
        args = pool.return_value.urlopen.call_args
        self.assertEqual(
            args.kwargs["headers"]["HASH-SIGNATURE"],
            hmac.new(SECRET.encode(), args.kwargs["body"], hashlib.sha256).hexdigest(),
        )
        self.assertEqual(pool.call_args.args[0], "8.8.8.8")
        self.assertEqual(pool.call_args.kwargs["assert_hostname"], "meet.example.org")
        self.assertEqual(pool.call_args.kwargs["server_hostname"], "meet.example.org")
        self.assertEqual(pool.call_args.kwargs["cert_reqs"], "CERT_REQUIRED")
        self.assertFalse(args.kwargs["redirect"])
        self.assertFalse(args.kwargs["retries"])
        self.assertNotIn(SECRET, repr(client))

    def test_ssrf_mixed_dns_metadata_private_ipv6_and_localhost_are_rejected(self):
        client = PlugNMeetClient(self.config)
        for addresses in (
            ["127.0.0.1"],
            ["169.254.169.254"],
            ["10.0.0.1"],
            ["::1"],
            ["8.8.8.8", "10.0.0.1"],
        ):
            rows = [(None, None, None, None, (ip, 443)) for ip in addresses]
            with (
                patch("modules.webinars.client.socket.getaddrinfo", return_value=rows),
                patch("modules.webinars.client.urllib3.HTTPSConnectionPool") as pool,
            ):
                with self.assertRaises(WebinarUnavailable):
                    client.call("/room/isRoomActive", {})
                pool.assert_not_called()

    def test_http_errors_redirect_large_gzip_and_invalid_json_fail_closed(self):
        client = PlugNMeetClient(self.config)
        for status, headers, body in (
            (302, {}, b""),
            (403, {}, b"secret"),
            (200, {}, b"{"),
            (200, {}, b"x" * 262145),
            (200, {"Content-Encoding": "gzip"}, b"bomb"),
        ):
            response = Mock(status=status, headers=headers)
            response.read.return_value = body
            with (
                patch("modules.webinars.client.public_address", return_value="8.8.8.8"),
                patch("modules.webinars.client.urllib3.HTTPSConnectionPool") as pool,
            ):
                pool.return_value.urlopen.return_value = response
                with self.assertRaises(WebinarUnavailable) as error:
                    client.call("/room/isRoomActive", {})
                self.assertNotIn(SECRET, str(error.exception))

    def test_webhook_current_proto_snake_string_timestamp_and_duplicate_are_idempotent(self):
        session = self.active_session()
        body, token, _ = self.signed_event(session)
        self.assertTrue(receive_event(body, token))
        self.assertFalse(receive_event(body, token))
        session.refresh_from_db()
        self.assertEqual(session.state, "ended")
        self.assertEqual(WebinarEvent.objects.count(), 1)

    def test_webhook_documented_camel_integer_timestamp_also_supported(self):
        session = self.active_session()
        body, _, claims = self.signed_event(session, "room_created")
        data = json.loads(body)
        data["createdAt"] = int(data.pop("created_at"))
        body = json.dumps(data).encode()
        claims["sha256"] = base64.b64encode(hashlib.sha256(body).digest()).decode()
        self.assertTrue(receive_event(body, jwt.encode(claims, SECRET, algorithm="HS256")))

    def test_webhook_wrong_key_issuer_alg_expiry_missing_claim_and_changed_body_rejected(self):
        session = self.active_session()
        body, token, claims = self.signed_event(session)
        tokens = [
            jwt.encode(claims, SECRET + "wrong", algorithm="HS256"),
            jwt.encode({**claims, "iss": "wrong"}, SECRET, algorithm="HS256"),
            jwt.encode(claims, SECRET, algorithm="HS512"),
            jwt.encode(
                {**claims, "exp": int(timezone.now().timestamp()) - 120}, SECRET, algorithm="HS256"
            ),
            jwt.encode(
                {key: value for key, value in claims.items() if key != "nbf"},
                SECRET,
                algorithm="HS256",
            ),
        ]
        for invalid in tokens:
            with self.assertRaises(InvalidWebhook):
                receive_event(body, invalid)
        with self.assertRaises(InvalidWebhook):
            receive_event(body + b" ", token)
        self.assertFalse(WebinarEvent.objects.exists())

    def test_room_finished_is_not_authoritative_end_and_late_events_do_not_reopen(self):
        session = self.active_session()
        body, token, _ = self.signed_event(session, "room_finished")
        receive_event(body, token)
        session.refresh_from_db()
        self.assertEqual(session.state, "active")
        body, token, _ = self.signed_event(session, "session_ended", "EV_end")
        receive_event(body, token)
        body, token, _ = self.signed_event(session, "room_started", "EV_late")
        receive_event(body, token)
        session.refresh_from_db()
        self.assertEqual(session.state, "ended")

    def test_participant_event_is_mapped_without_storing_raw_pii(self):
        session = self.active_session()
        participant = WebinarParticipant.objects.create(session=session, user=self.learner)
        body, token, _ = self.signed_event(
            session,
            "participant_joined",
            participant={
                "identity": participant.external_identity,
                "sid": "PA_contract",
                "name": self.learner.phone,
            },
        )
        receive_event(body, token)
        event = WebinarEvent.objects.get()
        self.assertEqual(event.participant_id, participant.pk)
        self.assertNotIn(self.learner.phone, str(WebinarEvent.objects.values().first()))

    def test_webhook_bad_sid_event_id_collision_and_oversize_rejected(self):
        session = self.active_session()
        body, token, claims = self.signed_event(session, "room_created")
        receive_event(body, token)
        for data in (
            {**json.loads(body), "room": {"room_id": session.room_id, "sid": "RM_wrong"}},
            {**json.loads(body), "event": "room_started"},
        ):
            changed = json.dumps(data).encode()
            claims["sha256"] = base64.b64encode(hashlib.sha256(changed).digest()).decode()
            with self.assertRaises(InvalidWebhook):
                receive_event(changed, jwt.encode(claims, SECRET, algorithm="HS256"))
        with self.assertRaises(InvalidWebhook):
            receive_event(b"x" * 65537, token)

    def test_webhook_http_is_csrf_exempt_but_signed_and_headers_must_agree(self):
        session = self.active_session()
        body, token, _ = self.signed_event(session)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(
            client.post(
                "/integrations/plugnmeet/webhook/", body, content_type="application/json"
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                "/integrations/plugnmeet/webhook/",
                body,
                content_type="application/json",
                HTTP_AUTHORIZATION=token,
                HTTP_HASH_TOKEN="different",
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                "/integrations/plugnmeet/webhook/",
                body,
                content_type="application/json",
                HTTP_AUTHORIZATION=token,
                HTTP_HASH_TOKEN=token,
            ).status_code,
            200,
        )

    def test_config_form_preserves_secrets_and_reset_probe_and_probe_is_superadmin_only(self):
        self.config.last_test_ok = True
        self.config.last_tested_at = timezone.now()
        form = WebinarConfigForm(
            {
                "server_url": self.config.server_url,
                "client_url": self.config.client_url,
                "enabled": True,
            },
            instance=self.config,
        )
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(decrypt_secret(saved.api_secret_ciphertext), SECRET)
        self.assertIsNone(saved.last_test_ok)
        self.client.force_login(self.manager)
        self.assertEqual(
            self.client.post("/settings/integrations/plugnmeet/test/").status_code, 403
        )
        self.client.force_login(self.root)
        with patch("modules.webinars.views.PlugNMeetClient") as factory:
            factory.return_value.call.return_value = {"status": True, "is_active": False}
            self.assertEqual(
                self.client.post("/settings/integrations/plugnmeet/test/").status_code, 302
            )
        self.config.refresh_from_db()
        self.assertTrue(self.config.last_test_ok)

    def test_foreign_or_courses_read_only_actor_never_calls_room_api(self):
        with patch("modules.webinars.services.PlugNMeetClient") as factory:
            with self.assertRaises(PermissionDenied):
                open_session(self.manager, self.foreign.pk)
            Grant.objects.filter(user=self.manager).delete()
            role = Role.objects.create(name="read-only", organization=self.org)
            role.capabilities.set(["courses.read"])
            Grant.objects.create(user=self.manager, organization=self.org, role=role)
            with self.assertRaises(PermissionDenied):
                open_session(self.manager, self.course.pk)
            factory.assert_not_called()
