import base64
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import jwt
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from modules.integrations.crypto import decrypt_secret

from .models import WebinarEvent, WebinarParticipant, WebinarSession

KINDS = {
    "room_created",
    "room_started",
    "room_finished",
    "session_ended",
    "participant_joined",
    "participant_left",
}


class InvalidWebhook(Exception):
    pass


@transaction.atomic
def receive_event(body, token):
    if not body or len(body) > 65536 or not token or len(token) > 8192:
        raise InvalidWebhook
    try:
        data = json.loads(body)
        room = data["room"]
        session = WebinarSession.objects.select_for_update().get(room_id=room["room_id"])
        claims = jwt.decode(
            token,
            decrypt_secret(session.api_secret_ciphertext),
            algorithms=["HS256"],
            issuer=decrypt_secret(session.api_key_ciphertext),
            leeway=30,
            options={"require": ["exp", "nbf", "iss", "sha256"]},
        )
        actual = base64.b64encode(hashlib.sha256(body).digest()).decode()
        if not isinstance(claims["sha256"], str) or not hmac.compare_digest(
            claims["sha256"], actual
        ):
            raise InvalidWebhook
        sid = room["sid"]
        if not isinstance(sid, str) or not re.fullmatch(r"[\w.-]{1,100}", sid):
            raise InvalidWebhook
        if session.external_sid and sid != session.external_sid:
            raise InvalidWebhook
        provider_id, kind = data["id"], data["event"]
        timestamp = data.get("created_at", data.get("createdAt"))
        if (
            "created_at" in data
            and "createdAt" in data
            and str(data["created_at"]) != str(data["createdAt"])
        ):
            raise InvalidWebhook
        if isinstance(timestamp, str) and re.fullmatch(r"[0-9]{1,12}", timestamp):
            timestamp = int(timestamp)
        if not isinstance(provider_id, str) or not re.fullmatch(r"[\w.-]{1,100}", provider_id):
            raise InvalidWebhook
        if (
            not isinstance(kind, str)
            or not isinstance(timestamp, int)
            or isinstance(timestamp, bool)
        ):
            raise InvalidWebhook
        occurred_at = datetime.fromtimestamp(timestamp, dt_timezone.utc)
        if occurred_at > timezone.now() + timedelta(
            seconds=60
        ) or occurred_at < session.created_at - timedelta(minutes=5):
            raise InvalidWebhook
        if kind not in KINDS:
            return False
        digest = hashlib.sha256(body).hexdigest()
        existing = WebinarEvent.objects.filter(provider_id=provider_id).first()
        if existing:
            if existing.payload_digest != digest or existing.session_id != session.pk:
                raise InvalidWebhook
            return False
        participant, participant_sid = None, ""
        if kind.startswith("participant_"):
            info = data["participant"]
            identity, participant_sid = info["identity"], info["sid"]
            if not isinstance(identity, str) or not re.fullmatch(r"lms-[a-f0-9]{32}", identity):
                raise InvalidWebhook
            if not isinstance(participant_sid, str) or not re.fullmatch(
                r"[\w.-]{1,100}", participant_sid
            ):
                raise InvalidWebhook
            participant = WebinarParticipant.objects.get(pk=identity[4:], session=session)
        event, created = WebinarEvent.objects.get_or_create(
            provider_id=provider_id,
            defaults={
                "session": session,
                "kind": kind,
                "occurred_at": occurred_at,
                "participant": participant,
                "participant_sid": participant_sid,
                "payload_digest": digest,
            },
        )
        if not created:
            if event.payload_digest != digest or event.session_id != session.pk:
                raise InvalidWebhook
            return False
        if not session.external_sid:
            session.external_sid = sid
            session.save(update_fields=["external_sid"])
        if kind == "session_ended" and session.state != WebinarSession.State.ENDED:
            session.state, session.ended_at = WebinarSession.State.ENDED, occurred_at
            session.save(update_fields=["state", "ended_at"])
        return True
    except (
        jwt.PyJWTError,
        ValidationError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        WebinarSession.DoesNotExist,
        WebinarParticipant.DoesNotExist,
    ):
        raise InvalidWebhook from None
