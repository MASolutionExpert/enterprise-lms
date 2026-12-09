import re
import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from modules.audit.service import record
from modules.courses.models import Course
from modules.courses.services import can_manage, learner_enrollments
from modules.integrations.models import WebinarConfig, validate_public_https

from .client import PlugNMeetClient, WebinarUnavailable
from .models import Webinar, WebinarParticipant, WebinarSession


def public_base():
    base = "https://" + settings.PUBLIC_DOMAIN
    try:
        validate_public_https(base)
    except ValidationError:
        raise WebinarUnavailable from None
    return base


def require_manager(actor, course):
    if not can_manage(actor, course, "webinars.manage"):
        raise PermissionDenied


def require_available(course, webinar):
    if (
        not course.organization.is_active
        or course.status != Course.Status.PUBLISHED
        or not webinar.enabled
    ):
        raise ValidationError("دوره منتشرشده و وبینار فعال لازم است")
    if course.ends_at and timezone.now() >= course.ends_at:
        raise ValidationError("زمان این دوره پایان یافته است")


@transaction.atomic
def save_webinar(actor, course_id, values):
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    require_manager(actor, course)
    webinar, _ = Webinar.objects.get_or_create(course=course)
    for field in ("enabled", "capacity", "duration_minutes", "allow_webcams"):
        if field in values:
            setattr(webinar, field, values[field])
    webinar.full_clean()
    webinar.save()
    record(actor, "webinar_settings_updated", webinar)
    return webinar


def room_payload(webinar, session):
    course = webinar.course
    base = public_base()
    return {
        "room_id": session.room_id,
        "max_participants": webinar.capacity,
        "empty_timeout": 900,
        "metadata": {
            "room_title": course.title,
            "webhook_url": base + "/integrations/plugnmeet/webhook/",
            "logout_url": base + f"/my-courses/{course.pk}/",
            "room_features": {
                "allow_webcams": webinar.allow_webcams,
                "mute_on_start": True,
                "allow_screen_share": True,
                "admin_only_webcams": not webinar.allow_webcams,
                "allow_view_other_webcams": False,
                "allow_view_other_users_list": False,
                "auto_gen_user_id": False,
                "room_duration": webinar.duration_minutes,
                "allow_raise_hand": True,
                "enable_analytics": False,
                "recording_features": {
                    "is_allow": False,
                    "is_allow_cloud": False,
                    "is_allow_local": False,
                },
                "chat_features": {"allow_chat": True, "allow_file_upload": False},
                "shared_note_pad_features": {"allowed_shared_note_pad": False},
                "whiteboard_features": {"allowed_whiteboard": True},
                "external_media_player_features": {"allowed_external_media_player": False},
                "waiting_room_features": {"is_active": False},
                "breakout_room_features": {"is_allow": False},
                "display_external_link_features": {"is_allow": False},
            },
            "default_lock_settings": {"lock_screen_sharing": True, "lock_chat_file_share": True},
        },
    }


def valid_sid(info, room_id):
    if not isinstance(info, dict) or info.get("room_id") != room_id:
        raise WebinarUnavailable
    sid = info.get("sid")
    if not isinstance(sid, str) or not re.fullmatch(r"[\w.-]{1,100}", sid):
        raise WebinarUnavailable
    return sid


@transaction.atomic
def open_session(actor, course_id):
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    require_manager(actor, course)
    webinar = Webinar.objects.select_for_update().get(course=course)
    require_available(course, webinar)
    existing = webinar.sessions.exclude(state=WebinarSession.State.ENDED).first()
    if existing:
        return existing
    config = WebinarConfig.objects.filter(pk=1).first()
    if not config:
        raise WebinarUnavailable
    client = PlugNMeetClient(config)
    validate_public_https(config.client_url)
    if not config.client_url:
        raise WebinarUnavailable
    public_base()
    session = WebinarSession.objects.create(
        webinar=webinar,
        room_id="lms-" + uuid.uuid4().hex,
        server_url=config.server_url,
        client_url=config.client_url,
        api_key_ciphertext=config.api_key_ciphertext,
        api_secret_ciphertext=config.api_secret_ciphertext,
        created_by=actor,
    )
    try:
        data = client.call("/room/create", room_payload(webinar, session))
        session.external_sid = valid_sid(data.get("room_info"), session.room_id)
        session.state = WebinarSession.State.ACTIVE
        session.checked_at = timezone.now()
    except WebinarUnavailable:
        session.state = WebinarSession.State.UNCERTAIN
    session.save()
    record(actor, "webinar_session_open_requested", session)
    return session


@transaction.atomic
def refresh_session(actor, course_id, end=False):
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    require_manager(actor, course)
    session = (
        WebinarSession.objects.select_for_update()
        .filter(webinar__course=course)
        .exclude(state=WebinarSession.State.ENDED)
        .first()
    )
    if not session:
        raise ValidationError("جلسه باز برای این دوره وجود ندارد")
    client = PlugNMeetClient(session)
    try:
        if end:
            client.call("/room/end", {"room_id": session.room_id})
            session.state = WebinarSession.State.ENDED
            session.ended_at = timezone.now()
        else:
            data = client.call("/room/isRoomActive", {"room_id": session.room_id})
            if not isinstance(data.get("is_active"), bool):
                raise WebinarUnavailable
            if data["is_active"]:
                info = client.call("/room/getActiveRoomInfo", {"room_id": session.room_id})
                room = info.get("room")
                if not isinstance(room, dict):
                    raise WebinarUnavailable
                sid = valid_sid(room.get("room_info"), session.room_id)
                if session.external_sid and session.external_sid != sid:
                    raise WebinarUnavailable
                session.external_sid = sid
                session.state = WebinarSession.State.ACTIVE
            else:
                session.state = WebinarSession.State.ENDED
                session.ended_at = timezone.now()
        session.checked_at = timezone.now()
    except WebinarUnavailable:
        session.state = WebinarSession.State.UNCERTAIN
    session.save()
    record(actor, "webinar_session_end_requested" if end else "webinar_status_checked", session)
    return session


@transaction.atomic
def join_session(actor, course_id, moderator=False):
    if not moderator and not getattr(actor, "is_verified", lambda: False)():
        raise PermissionDenied
    course = Course.objects.select_for_update().select_related("organization").get(pk=course_id)
    if moderator:
        require_manager(actor, course)
    elif not learner_enrollments(actor).filter(course=course).exists():
        raise PermissionDenied
    webinar = Webinar.objects.select_for_update().get(course=course)
    require_available(course, webinar)
    if not moderator and course.starts_at and timezone.now() < course.starts_at:
        raise ValidationError("زمان ورود فراگیران هنوز نرسیده است")
    if not WebinarConfig.objects.filter(pk=1, enabled=True).exists():
        raise WebinarUnavailable
    session = webinar.sessions.filter(state=WebinarSession.State.ACTIVE).first()
    if not session:
        raise ValidationError("مدرس هنوز اتاق وبینار را آماده نکرده است")
    participant, _ = WebinarParticipant.objects.get_or_create(session=session, user=actor)
    participant.is_moderator = bool(moderator)
    participant.save()
    name = actor.get_full_name().strip()
    if not name or actor.phone in name or len(re.sub(r"\D", "", name)) >= 7:
        name = ("مدرس " if moderator else "فراگیر ") + participant.pk.hex[:8]
    token = (
        PlugNMeetClient(session)
        .call(
            "/room/getJoinToken",
            {
                "room_id": session.room_id,
                "user_info": {
                    "name": name[:100],
                    "user_id": participant.external_identity,
                    "is_admin": bool(moderator),
                    "is_hidden": False,
                    "user_metadata": {
                        "preferred_lang": "fa-IR",
                        "lock_settings": {
                            "lock_screen_sharing": not moderator,
                            "lock_chat_file_share": True,
                        },
                    },
                },
            },
        )
        .get("token")
    )
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{10,16384}", token):
        raise WebinarUnavailable
    actor.refresh_from_db()
    course.refresh_from_db()
    course.organization.refresh_from_db()
    webinar.refresh_from_db()
    session.refresh_from_db()
    require_available(course, webinar)
    if (
        session.state != WebinarSession.State.ACTIVE
        or not WebinarConfig.objects.filter(pk=1, enabled=True).exists()
    ):
        raise WebinarUnavailable
    if moderator:
        require_manager(actor, course)
    elif not learner_enrollments(actor).filter(course=course).exists():
        raise PermissionDenied
    record(
        actor,
        "webinar_moderator_join_issued" if moderator else "webinar_learner_join_issued",
        participant,
    )
    return session.client_url + "?" + urlencode({"access_token": token})
