import json

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from rest_framework.decorators import api_view
from rest_framework.response import Response

from modules.audit.service import record

from .phones import normalize_phone
from .throttle import allow_login


@require_GET
def csrf(request):
    return JsonResponse({"csrfToken": get_token(request)})


@require_POST
@csrf_protect
def management_login(request):
    if request.content_type != "application/json":
        return JsonResponse({"detail": "JSON required"}, status=415)
    try:
        body = json.loads(request.body)
        phone = normalize_phone(body.get("phone"))
        password = body.get("password")
        if not isinstance(password, str) or len(password) > 1024:
            raise ValueError
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError, ValueError, AttributeError):
        if not allow_login(request, "invalid"):
            return JsonResponse({"detail": "تلاش بیش از حد"}, status=429)
        return JsonResponse({"detail": "ورودی نامعتبر"}, status=400)
    if not allow_login(request, phone):
        return JsonResponse({"detail": "تلاش بیش از حد"}, status=429)
    user = authenticate(request, phone=phone, password=password)
    if user is None or not user.is_staff:
        return JsonResponse({"detail": "اطلاعات ورود معتبر نیست"}, status=401)
    if (
        not user.is_superuser
        and not user.grants.filter(
            is_active=True, organization__is_active=True, role__is_active=True
        ).exists()
    ):
        return JsonResponse({"detail": "اطلاعات ورود معتبر نیست"}, status=401)
    login(request, user)
    record(user, "management_login", user)
    return JsonResponse({"id": user.pk, "phone": user.phone})


@require_POST
@csrf_protect
def management_logout(request):
    if request.user.is_authenticated:
        record(request.user, "logout", request.user)
    logout(request)
    return JsonResponse({"ok": True})


@api_view(["GET"])
def me(request):
    return Response(
        {
            "id": request.user.pk,
            "phone": request.user.phone,
            "name": request.user.get_full_name(),
            "is_superadmin": request.user.is_superuser,
        }
    )


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "version": settings.RELEASE_VERSION})
