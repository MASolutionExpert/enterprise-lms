from .models import AuditEvent


def record(actor, action, target):
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        target_type=target._meta.label_lower,
        target_id=str(target.pk),
    )
