from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from modules.audit.service import record
from modules.identity.models import User

from .models import Capability, Grant, Role
from .policy import has_capability


def actor_capabilities(actor, organization):
    return {
        code
        for code in Capability.objects.values_list("code", flat=True)
        if has_capability(actor, code, organization)
    }


def require_capability(actor, code, organization):
    if not has_capability(actor, code, organization):
        raise PermissionDenied


def validate_role_delegation(actor, organization, role, target=None, require_active=True):
    if (require_active and not role.is_active) or role.organization_id not in (
        None,
        organization.pk,
    ):
        raise ValidationError("نقش برای این سازمان مجاز نیست")
    if target and (target.pk == actor.pk or target.is_superuser):
        raise PermissionDenied("تغییر دسترسی خود یا سوپرادمین مجاز نیست")
    codes = set(role.capabilities.values_list("code", flat=True))
    require_capability(actor, "roles.manage" if codes else "users.manage", organization)
    if not codes <= actor_capabilities(actor, organization):
        raise PermissionDenied("واگذاری مجوز خارج از محدوده شما مجاز نیست")


@transaction.atomic
def add_member(actor, organization, phone, first_name, last_name, role, password=""):
    require_capability(actor, "users.manage", organization)
    user = User.objects.select_for_update().filter(phone=phone).first()
    validate_role_delegation(actor, organization, role, user)
    if not user:
        managerial = role.capabilities.exists()
        if managerial:
            if not password:
                raise ValidationError("برای عضو مدیریتی جدید رمز لازم است")
            draft = User(phone=phone, first_name=first_name, last_name=last_name)
            validate_password(password, draft)
        user = User.objects.create_user(
            phone,
            password if managerial else None,
            first_name=first_name,
            last_name=last_name,
            is_staff=managerial,
        )
        record(actor, "member_created", user)
    elif role.capabilities.exists() and not user.is_staff:
        raise ValidationError("تبدیل حساب موجود به مدیریتی باید توسط سوپرادمین انجام شود")
    grant, created = Grant.objects.get_or_create(
        user=user,
        organization=organization,
        role=role,
        resource_type="organization",
        resource_id=None,
    )
    if not created:
        if grant.is_active:
            raise ValidationError("این دسترسی قبلاً فعال است")
        grant.is_active = True
        grant.save()
    record(actor, "grant_assigned", grant)
    return user


@transaction.atomic
def save_role(actor, organization, name, capabilities, role=None):
    creating = role is None
    require_capability(actor, "roles.manage", organization)
    codes = set(capabilities)
    if not codes <= actor_capabilities(actor, organization):
        raise PermissionDenied("مجوز درخواستی خارج از محدوده شماست")
    if role:
        role = Role.objects.select_for_update().get(pk=role.pk, organization=organization)
        if (
            not actor.is_superuser
            and Grant.objects.filter(
                user=actor, organization=organization, role=role, is_active=True
            ).exists()
        ):
            raise PermissionDenied("نقش فعال خود را نمی‌توانید تغییر دهید")
    else:
        role = Role(organization=organization)
    role.name = name
    role.full_clean()
    role.save()
    role.capabilities.set(codes)
    record(actor, "role_created" if creating else "role_updated", role)
    return role


@transaction.atomic
def revoke_grant(actor, organization, grant_id):
    grant = Grant.objects.select_for_update().get(pk=grant_id, organization=organization)
    validate_role_delegation(actor, organization, grant.role, grant.user, require_active=False)
    grant.is_active = False
    grant.save()
    record(actor, "grant_revoked", grant)
