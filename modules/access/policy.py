from django.db.models import Q

from .models import Capability, Grant


def has_capability(user, code, organization, resource_type="organization", resource_id=None):
    if not user.is_authenticated or not user.is_active or not organization.is_active:
        return False
    if not user.is_staff:
        return False
    if not Capability.objects.filter(pk=code).exists():
        return False
    if resource_type not in ("organization", "course"):
        return False
    if (resource_type == "organization") != (resource_id is None):
        return False
    if resource_type == "course":
        from modules.courses.models import Course

        if not Course.objects.filter(pk=resource_id, organization=organization).exists():
            return False
    if user.is_superuser:
        return True
    scope = Q(resource_type="organization", resource_id__isnull=True)
    if resource_type != "organization":
        scope |= Q(resource_type=resource_type, resource_id=resource_id)
    return Grant.objects.filter(
        scope,
        Q(role__organization__isnull=True) | Q(role__organization=organization),
        user=user,
        organization=organization,
        is_active=True,
        role__is_active=True,
        role__capabilities__code=code,
    ).exists()
