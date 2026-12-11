from django.core.management.base import BaseCommand
from django.db import transaction
from django_q.models import Schedule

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
                "users.manage",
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
        Schedule.objects.get_or_create(
            name="lms-security-cleanup",
            defaults={
                "func": "modules.identity.maintenance.clear_expired_security_state",
                "schedule_type": Schedule.MINUTES,
                "minutes": 5,
                "repeats": -1,
            },
        )
        Schedule.objects.get_or_create(
            name="lms-exam-expiry",
            defaults={
                "func": "modules.exams.services.finalize_expired_attempts",
                "schedule_type": Schedule.MINUTES,
                "minutes": 1,
                "repeats": -1,
            },
        )
        self.stdout.write(
            self.style.SUCCESS("Access catalog seeded; existing role grants preserved")
        )
