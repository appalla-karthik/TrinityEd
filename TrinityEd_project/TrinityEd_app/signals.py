# TrinityEd_app/signals.py

from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from accounts.models import User
from .monitoring import record_event
from .models import AcademicSnapshot, Alert, Student
from .utils.ml_models import TITLE, load_model, sync_alert

@receiver(post_save, sender=User)
def create_student_for_user(sender, instance, created, **kwargs):
    """
    Automatically create/update a Student object 
    whenever a User with role='student' is saved.
    """
    if instance.role == 'student' and not instance.is_superuser:
        Student.objects.update_or_create(
            user=instance,
            defaults={
                "name": instance.get_full_name() or instance.username,
            }
        )


@receiver(post_save, sender=AcademicSnapshot)
def update_risk_alert(sender, instance, raw, using, **kwargs):
    if not raw:
        student = Student.objects.using(using).select_related("academic_snapshot").get(pk=instance.pk)
        models = load_model()
        sync_alert(student, models)
        record_event(student.academic_snapshot, models, getattr(instance, "_risk_source", "Record edit"), using)


@receiver(post_delete, sender=AcademicSnapshot)
def close_risk_alert(sender, instance, using, **kwargs):
    Alert.objects.using(using).filter(student_id=instance.student_id, title=TITLE).update(
        is_read=True, type="info", description="Screening closed. Academic snapshot removed.")
