import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, RequestDataTooBig, ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from modules.audit.service import record
from modules.courses.services import learner_enrollments
from modules.courses.views import context, managed_course
from modules.identity.throttle import allow_attempt
from modules.integrations.models import WebinarConfig

from .client import PlugNMeetClient, WebinarUnavailable
from .forms import WebinarForm
from .models import Webinar
from .services import join_session, open_session, refresh_session, require_manager, save_webinar
from .webhooks import InvalidWebhook, receive_event


def no_store(response, token_redirect=False):
    response["Cache-Control"] = "no-store, private"
    response["Referrer-Policy"] = "no-referrer" if token_redirect else "same-origin"
    return response


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def settings_panel(request, organization_id, course_id):
    course = managed_course(request, organization_id, course_id)
    require_manager(request.user, course)
    webinar = Webinar.objects.filter(course=course).first() or Webinar(course=course)
    form = WebinarForm(request.POST or None, instance=webinar)
    if request.method == "POST" and form.is_valid():
        save_webinar(request.user, course.pk, form.cleaned_data)
        messages.success(request, "تنظیمات وبینار ذخیره شد؛ اتاق با دکمه شروع جلسه ایجاد می‌شود")
        return redirect("webinars:settings", organization_id=organization_id, course_id=course_id)
    sessions = webinar.sessions.all() if webinar.pk else []
    current = webinar.sessions.exclude(state="ended").first() if webinar.pk else None
    return no_store(
        render(
            request,
            "webinars/settings.html",
            {
                **context(request, course),
                "form": form,
                "webinar": webinar,
                "sessions": sessions[:10],
                "current": current,
                "integration_enabled": WebinarConfig.objects.filter(pk=1, enabled=True).exists(),
            },
        )
    )


@login_required(login_url="portal:management_login")
@require_POST
def session_action(request, organization_id, course_id, action):
    course = managed_course(request, organization_id, course_id)
    require_manager(request.user, course)
    if action not in ("open", "refresh", "end", "join"):
        raise Http404
    if not allow_attempt(f"webinar-management:{request.user.pk}:{course.pk}", 60):
        return no_store(HttpResponse("تعداد درخواست‌ها بیش از حد مجاز است", status=429))
    try:
        if action == "join":
            response = HttpResponse(status=303)
            response["Location"] = join_session(request.user, course.pk, moderator=True)
            return no_store(response, token_redirect=True)
        session = (
            open_session(request.user, course.pk)
            if action == "open"
            else refresh_session(request.user, course.pk, end=action == "end")
        )
        if session.state == "uncertain":
            messages.warning(
                request, "نتیجه موتور قطعی نیست؛ پیش از تلاش دوباره «بررسی وضعیت موتور» را بزنید"
            )
        else:
            messages.success(request, "وضعیت جلسه: " + session.get_state_display())
    except (WebinarUnavailable, ValidationError, Webinar.DoesNotExist):
        messages.error(
            request, "عملیات وبینار تأیید نشد؛ تنظیمات دوره، زمان و اتصال موتور را بررسی کنید"
        )
    return redirect("webinars:settings", organization_id=organization_id, course_id=course_id)


@login_required(login_url="portal:login")
@require_POST
def learner_join(request, course_id):
    if request.session.get("auth_method") != "sms" or not request.user.is_verified():
        return redirect("portal:login")
    get_object_or_404(learner_enrollments(request.user), course_id=course_id)
    if not allow_attempt(f"webinar-join:{request.user.pk}:{course_id}", 30):
        return no_store(HttpResponse("تعداد درخواست‌ها بیش از حد مجاز است", status=429))
    try:
        response = HttpResponse(status=303)
        response["Location"] = join_session(request.user, course_id)
        return no_store(response, token_redirect=True)
    except (WebinarUnavailable, ValidationError, Webinar.DoesNotExist):
        messages.error(
            request, "ورود تأیید نشد؛ فعال بودن جلسه، زمان دوره و اتصال موتور را بررسی کنید"
        )
        return redirect("courses:learner", course_id=course_id)


@login_required(login_url="portal:management_login")
@require_POST
def test_connection(request):
    if not request.user.is_superuser or not request.user.is_active:
        raise PermissionDenied
    config = get_object_or_404(WebinarConfig, pk=1)
    if not allow_attempt(f"webinar-probe:{request.user.pk}", 20):
        return HttpResponse("تعداد درخواست‌ها بیش از حد مجاز است", status=429)
    try:
        data = PlugNMeetClient(config, require_enabled=False).call(
            "/room/isRoomActive", {"room_id": "lms-check-" + uuid.uuid4().hex}
        )
        config.last_test_ok = isinstance(data.get("is_active"), bool)
    except WebinarUnavailable:
        config.last_test_ok = False
    config.last_tested_at = timezone.now()
    updated = WebinarConfig.objects.filter(
        pk=config.pk,
        server_url=config.server_url,
        client_url=config.client_url,
        enabled=config.enabled,
        api_key_ciphertext=config.api_key_ciphertext,
        api_secret_ciphertext=config.api_secret_ciphertext,
    ).update(last_tested_at=config.last_tested_at, last_test_ok=config.last_test_ok)
    if not updated:
        messages.warning(request, "تنظیمات هنگام آزمون تغییر کرده‌اند؛ اتصال را دوباره بررسی کنید")
        return redirect("portal:integrations")
    record(request.user, "webinar_connection_tested", config)
    if config.last_test_ok:
        messages.success(
            request, "احراز API موتور در این لحظه تأیید شد؛ رسانه و TLS کلاینت جداگانه آزموده شوند"
        )
    else:
        messages.error(request, "احراز API موتور تأیید نشد؛ کلیدها، HTTPS و شبکه را بررسی کنید")
    return redirect("portal:integrations")


@csrf_exempt
@require_POST
def webhook(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > 65536:
            return HttpResponse(status=413)
        authorization = request.headers.get("Authorization", "")
        token = authorization.removeprefix("Bearer ") or request.headers.get("Hash-Token", "")
        other = request.headers.get("Hash-Token", "")
        if other and other != token:
            raise InvalidWebhook
        receive_event(request.body, token)
    except RequestDataTooBig:
        return HttpResponse(status=413)
    except (InvalidWebhook, ValueError):
        return HttpResponse(status=403)
    return no_store(JsonResponse({"accepted": True}))
