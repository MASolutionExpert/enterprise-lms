from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm

from modules.access.models import Capability, Grant, Role
from modules.audit.models import AuditEvent
from modules.audit.service import record
from modules.identity.models import User
from modules.identity.phones import normalize_phone
from modules.organizations.models import Organization


class SuperAdminSite(admin.AdminSite):
    site_header = "مدیریت کل سامانه آموزش سازمانی"
    site_title = "آموزش سازمانی"

    def has_permission(self, request):
        return request.user.is_active and request.user.is_staff and request.user.is_superuser


site = SuperAdminSite(name="superadmin")


class AuditedAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        record(request.user, "updated" if change else "created", obj)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        record(request.user, "relations_saved", form.instance)

    def has_delete_permission(self, request, obj=None):
        return False


class PhoneFormMixin:
    def clean_phone(self):
        return normalize_phone(self.cleaned_data["phone"])


class CreateUserForm(PhoneFormMixin, AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("phone",)
        field_classes = {"phone": forms.CharField}


class ChangeUserForm(PhoneFormMixin, UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"
        field_classes = {"phone": forms.CharField}


@admin.register(User, site=site)
class AccountAdmin(AuditedAdmin, UserAdmin):
    add_form = CreateUserForm
    form = ChangeUserForm
    ordering = ("phone",)
    list_display = ("phone", "first_name", "last_name", "is_staff", "is_superuser", "is_active")
    search_fields = ("phone", "first_name", "last_name")
    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        ("مشخصات", {"fields": ("first_name", "last_name", "email")}),
        ("وضعیت", {"fields": ("is_active", "is_staff", "is_superuser")}),
        ("تاریخ", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"fields": ("phone", "password1", "password2", "is_staff", "is_superuser")}),
    )
    filter_horizontal = ()


site.register(Organization, AuditedAdmin)
site.register(Role, AuditedAdmin)
site.register(Grant, AuditedAdmin)


@admin.register(Capability, site=site)
class CapabilityAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditEvent, site=site)
class AuditAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "target_type", "target_id", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
