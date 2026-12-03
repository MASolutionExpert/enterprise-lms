from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from modules.access.models import Capability
from modules.access.policy import has_capability

from .models import Organization


@api_view(["GET"])
def context(request, organization_id):
    organization = get_object_or_404(Organization, pk=organization_id, is_active=True)
    if not has_capability(request.user, "organization.read", organization):
        return Response({"detail": "دسترسی مجاز نیست"}, status=403)
    capabilities = [
        code
        for code in Capability.objects.values_list("code", flat=True).order_by("code")
        if has_capability(request.user, code, organization)
    ]
    return Response(
        {"id": str(organization.id), "name": organization.name, "capabilities": capabilities}
    )
