from django.core.management.base import BaseCommand
from django.db import transaction

from modules.access.models import Capability, Role

CAPABILITIES = {
    "organization.read": "مشاهده سازمان",
    "organization.manage": "مدیریت سازمان",
    "users.manage": "مدیریت کاربران",
    "roles.manage": "مدیریت نقش‌ها",
    "courses.read": "مشاهده دوره",
    "courses.manage": "مدیریت دوره",
    "enrollments.manage": "مدیریت ثبت‌نام",
    "exams.manage": "مدیریت آزمون",
    "reports.read": "مشاهده گزارش",
    "reports.export": "خروجی گزارش",
    "webinars.manage": "مدیریت وبینار",
    "integrations.manage": "مدیریت اتصال‌ها",
}


class Command(BaseCommand):
    help = "Idempotently seed capability catalog and default role templates"

    @transaction.atomic
    def handle(self, *args, **options):
        for code, name in CAPABILITIES.items():
            Capability.objects.get_or_create(code=code, defaults={"name": name})
        roles = {
            "organization_admin": [c for c in CAPABILITIES if c != "integrations.manage"],
            "operator": [
                "organization.read",
                "courses.read",
                "courses.manage",
                "enrollments.manage",
                "exams.manage",
                "reports.read",
                "reports.export",
                "webinars.manage",
            ],
            "learner": [],
        }
        for name, codes in roles.items():
            role, created = Role.objects.get_or_create(name=name, organization=None)
            if created:
                role.capabilities.set(codes)
        self.stdout.write(
            self.style.SUCCESS("Access catalog seeded; existing role grants preserved")
        )
