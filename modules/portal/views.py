from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import login as otp_login

from modules.access.models import Grant, Role
from modules.access.policy import has_capability
from modules.access.services import actor_capabilities, add_member, revoke_grant, save_role
from modules.audit.service import record
from modules.identity.authentication import LoginRateLimited, authenticate_manager
from modules.identity.models import User
from modules.identity.otp import OTPRateLimited, eligible_learner, request_code, verify_code
from modules.integrations.forms import SMSConfigForm, WebinarConfigForm
from modules.integrations.models import SMSProvider, WebinarConfig
from modules.integrations.sms import SMSUnavailable
from modules.organizations.models import Organization

from .forms import ManagementLoginForm, MemberForm, OrganizationForm, OTPForm, PhoneForm, RoleForm


def organizations_for(user):
    if user.is_superuser:
        return Organization.objects.filter(is_active=True).order_by("name")
    candidates = Organization.objects.filter(
        is_active=True, grant__user=user, grant__is_active=True
    ).distinct()
    if not user.is_staff:
        from modules.courses.services import learner_enrollments

        return Organization.objects.filter(
            pk__in=learner_enrollments(user).values_list("course__organization_id", flat=True)
        ).order_by("name")
    from modules.courses.services import management_courses

    ids = [
        o.pk
        for o in candidates
        if has_capability(user, "organization.read", o) or management_courses(user, o).exists()
    ]
    return candidates.filter(pk__in=ids).order_by("name")


def portal_context(request, organization=None):
    organizations = organizations_for(request.user)
    return {
        "organizations": organizations,
        "organization": organization,
        "caps": actor_capabilities(request.user, organization) if organization else set(),
    }


def scoped_organization(request, organization_id, capability):
    organization = get_object_or_404(Organization, pk=organization_id, is_active=True)
    if not has_capability(request.user, capability, organization):
        raise Http404
    return organization


@require_POST
def session_logout(request):
    if request.user.is_authenticated:
        record(request.user, "logout", request.user)
    logout(request)
    return redirect("portal:login")


@require_http_methods(["GET", "POST"])
def learner_login(request):
    if request.user.is_authenticated:
        return redirect("portal:dashboard")
    form = PhoneForm(request.POST or None)
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            challenge = request_code(request, form.cleaned_data["phone"])
        except SMSUnavailable:
            form.add_error(None, "ارسال پیامک هنوز توسط مدیر تنظیم نشده یا موقتاً در دسترس نیست")
            status = 503
        except OTPRateLimited:
            form.add_error(None, "تعداد درخواست‌ها بیش از حد مجاز است؛ ۱۵ دقیقه بعد امتحان کنید")
            status = 429
        else:
            request.session["otp_challenge"] = challenge
            return redirect("portal:verify")
    return render(request, "portal/login.html", {"form": form, "mode": "learner"}, status=status)


@require_http_methods(["GET", "POST"])
def management_login(request):
    if request.user.is_authenticated:
        return redirect("portal:dashboard")
    form = ManagementLoginForm(request.POST or None)
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            user = authenticate_manager(request, **form.cleaned_data)
        except LoginRateLimited:
            form.add_error(None, "تلاش بیش از حد؛ ۱۵ دقیقه بعد امتحان کنید")
            status = 429
        else:
            if user:
                login(request, user)
                request.session["auth_method"] = "password"
                record(user, "management_login", user)
                return redirect("portal:dashboard")
            form.add_error(None, "اطلاعات ورود معتبر نیست")
    return render(request, "portal/login.html", {"form": form, "mode": "management"}, status=status)


@require_http_methods(["GET", "POST"])
def learner_verify(request):
    challenge = request.session.get("otp_challenge")
    if not challenge:
        return redirect("portal:login")
    form = OTPForm(request.POST or None)
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            device = verify_code(request, challenge, form.cleaned_data["code"])
        except OTPRateLimited:
            form.add_error(None, "تلاش بیش از حد؛ بعداً امتحان کنید")
            status = 429
        else:
            if device:
                login(request, device.user, backend="django.contrib.auth.backends.ModelBackend")
                otp_login(request, device)
                request.session.pop("otp_challenge", None)
                request.session["auth_method"] = "sms"
                return redirect("portal:dashboard")
            form.add_error(None, "کد نامعتبر، منقضی یا مصرف‌شده است")
    return render(request, "portal/login.html", {"form": form, "mode": "verify"}, status=status)


@login_required(login_url="portal:login")
def dashboard(request):
    if not request.user.is_staff and not eligible_learner(request.user):
        logout(request)
        return redirect("portal:login")
    context = portal_context(request)
    if not request.user.is_staff:
        if request.session.get("auth_method") != "sms" or not request.user.is_verified():
            logout(request)
            return redirect("portal:login")
        from django.core.paginator import Paginator

        from modules.courses.services import learner_enrollments

        context["page_obj"] = Paginator(
            learner_enrollments(request.user).order_by("-course__created_at"), 25
        ).get_page(request.GET.get("page"))
    if (
        request.user.is_staff
        and not request.user.is_superuser
        and context["organizations"].count() == 1
    ):
        organization = context["organizations"].first()
        target = (
            "portal:organization"
            if has_capability(request.user, "organization.read", organization)
            else "courses:list"
        )
        return redirect(target, organization_id=organization.pk)
    if request.user.is_superuser:
        context.update(
            organization_count=Organization.objects.count(),
            member_count=User.objects.count(),
            role_count=Role.objects.count(),
        )
    return render(request, "portal/dashboard.html", context)


@login_required(login_url="portal:management_login")
def organization_dashboard(request, organization_id):
    organization = scoped_organization(request, organization_id, "organization.read")
    context = portal_context(request, organization)
    context.update(
        member_count=User.objects.filter(grants__organization=organization, grants__is_active=True)
        .distinct()
        .count(),
        grant_count=Grant.objects.filter(organization=organization, is_active=True).count(),
        role_count=Role.objects.filter(
            Q(organization=organization) | Q(organization__isnull=True), is_active=True
        ).count(),
    )
    return render(request, "portal/organization.html", context)


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def create_organization(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    form = OrganizationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            organization = form.save()
            record(request.user, "organization_created", organization)
        messages.success(request, "سازمان ایجاد شد")
        return redirect("portal:organization", organization_id=organization.pk)
    return render(
        request,
        "portal/form.html",
        {
            **portal_context(request),
            "form": form,
            "title": "ایجاد سازمان",
            "description": "ساخت فضای مستقل برای کاربران و مجوزهای سازمان.",
        },
    )


@login_required(login_url="portal:management_login")
def members(request, organization_id):
    organization = scoped_organization(request, organization_id, "users.manage")
    rows = (
        User.objects.filter(
            Q(grants__organization=organization, grants__is_active=True)
            | Q(enrollments__course__organization=organization, enrollments__is_active=True)
        )
        .distinct()
        .order_by("phone")
    )
    context = portal_context(request, organization)
    context["members"] = rows
    return render(request, "portal/members.html", context)


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def member_create(request, organization_id):
    organization = scoped_organization(request, organization_id, "users.manage")
    form = MemberForm(request.POST or None, actor=request.user, organization=organization)
    if request.method == "POST" and form.is_valid():
        try:
            add_member(request.user, organization, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "شماره یا دسترسی هم‌زمان ثبت شد؛ اطلاعات را دوباره بررسی کنید")
        else:
            messages.success(request, "عضو و دسترسی سازمانی ثبت شد")
            return redirect("portal:members", organization_id=organization.pk)
    return render(
        request,
        "portal/form.html",
        {
            **portal_context(request, organization),
            "form": form,
            "title": "افزودن عضو",
            "description": (
                "تنها مجوزهای مجاز قابل واگذاری‌اند؛ اطلاعات سراسری حساب موجود تغییر نمی‌کند."
            ),
        },
    )


@login_required(login_url="portal:management_login")
def roles(request, organization_id):
    organization = scoped_organization(request, organization_id, "roles.manage")
    context = portal_context(request, organization)
    context["roles"] = (
        Role.objects.filter(Q(organization=organization) | Q(organization__isnull=True))
        .prefetch_related("capabilities")
        .order_by("name")
    )
    return render(request, "portal/roles.html", context)


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def role_edit(request, organization_id, role_id=None):
    organization = scoped_organization(request, organization_id, "roles.manage")
    role = get_object_or_404(Role, pk=role_id, organization=organization) if role_id else None
    form = RoleForm(
        request.POST or None,
        actor=request.user,
        organization=organization,
        initial={"name": role.name, "capabilities": role.capabilities.all()} if role else None,
    )
    if request.method == "POST" and form.is_valid():
        try:
            save_role(
                request.user,
                organization,
                form.cleaned_data["name"],
                [c.code for c in form.cleaned_data["capabilities"]],
                role,
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "نام نقش تکراری است")
        else:
            messages.success(request, "نقش ثبت شد")
            return redirect("portal:roles", organization_id=organization.pk)
    return render(
        request,
        "portal/form.html",
        {
            **portal_context(request, organization),
            "form": form,
            "title": "ویرایش نقش" if role else "ساخت نقش اختصاصی",
            "description": "مجوزها باید زیرمجموعه دسترسی شما باشند؛ نقش فعال خود قابل افزایش نیست.",
        },
    )


@login_required(login_url="portal:management_login")
def access(request, organization_id):
    organization = scoped_organization(request, organization_id, "roles.manage")
    context = portal_context(request, organization)
    context["grants"] = (
        Grant.objects.filter(organization=organization)
        .select_related("user", "role")
        .order_by("user__phone")
    )
    return render(request, "portal/access.html", context)


@login_required(login_url="portal:management_login")
@require_POST
def access_revoke(request, organization_id, grant_id):
    organization = scoped_organization(request, organization_id, "roles.manage")
    get_object_or_404(Grant, pk=grant_id, organization=organization)
    revoke_grant(request.user, organization, grant_id)
    messages.success(request, "دسترسی لغو شد")
    return redirect("portal:access", organization_id=organization.pk)


@login_required(login_url="portal:management_login")
@require_http_methods(["GET", "POST"])
def integrations(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    sms = SMSProvider.objects.filter(pk=1).first() or SMSProvider(pk=1)
    webinar = WebinarConfig.objects.filter(pk=1).first() or WebinarConfig(pk=1)
    section = request.POST.get("section")
    sms_form = SMSConfigForm(request.POST if section == "sms" else None, instance=sms, prefix="sms")
    webinar_form = WebinarConfigForm(
        request.POST if section == "webinar" else None, instance=webinar, prefix="webinar"
    )
    form = sms_form if section == "sms" else webinar_form if section == "webinar" else None
    if request.method == "POST" and form and form.is_valid():
        with transaction.atomic():
            obj = form.save()
            record(request.user, "integration_updated", obj)
        messages.success(request, "تنظیمات ذخیره شد؛ ذخیره تنظیمات به معنی تأیید اتصال واقعی نیست")
        return redirect("portal:integrations")
    return render(
        request,
        "portal/integrations.html",
        {
            **portal_context(request),
            "sms_form": sms_form,
            "webinar_form": webinar_form,
            "sms_has_secret": bool(sms.api_key_ciphertext),
            "webinar_has_secret": bool(webinar.api_secret_ciphertext),
            "webinar_enabled": webinar.enabled,
            "webinar_last_tested_at": webinar.last_tested_at,
            "webinar_last_test_ok": webinar.last_test_ok,
            "sms_enabled": sms.enabled,
        },
    )
