import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Capability(models.Model):
    code = models.CharField(max_length=100, primary_key=True)
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.code


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, null=True, blank=True
    )
    name = models.CharField(max_length=100)
    capabilities = models.ManyToManyField(Capability, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                condition=Q(organization__isnull=False),
                name="role_tenant_name",
            ),
            models.UniqueConstraint(
                fields=["name"], condition=Q(organization__isnull=True), name="role_template_name"
            ),
        ]

    def __str__(self):
        return f"{self.organization or 'template'} / {self.name}"


class Grant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="grants"
    )
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    resource_type = models.CharField(
        max_length=50,
        default="organization",
        choices=[("organization", "سازمان"), ("course", "دوره")],
    )
    resource_id = models.UUIDField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(resource_type="organization", resource_id__isnull=True)
                    | Q(resource_type="course", resource_id__isnull=False)
                ),
                name="grant_valid_scope",
            ),
            models.UniqueConstraint(
                fields=["user", "organization", "role", "resource_type", "resource_id"],
                nulls_distinct=False,
                name="grant_unique_scope",
            ),
        ]

    def clean(self):
        super().clean()
        if self.role_id and self.role.organization_id not in (None, self.organization_id):
            raise ValidationError("نقش متعلق به سازمان دیگری است")
        if (self.resource_type == "organization") != (self.resource_id is None):
            raise ValidationError("محدوده دسترسی معتبر نیست")
        if self.resource_type == "course" and self.resource_id:
            from modules.courses.models import Course

            if not Course.objects.filter(
                pk=self.resource_id, organization_id=self.organization_id
            ).exists():
                raise ValidationError("دوره متعلق به این سازمان نیست یا وجود ندارد")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
