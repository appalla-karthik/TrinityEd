from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from TrinityEd_app.monitoring import record_event
from TrinityEd_app.models import Student
from TrinityEd_app.utils.ml_models import load_model, sync_alert


class Command(BaseCommand):
    help = "Refresh internal screening alerts after training or bulk edits."

    @transaction.atomic
    def handle(self, **options):
        model = load_model()
        if not model:
            raise CommandError("Run train_risk first.")
        for student in Student.objects.select_related("academic_snapshot").iterator():
            sync_alert(student, model)
            if hasattr(student, "academic_snapshot"):
                record_event(student.academic_snapshot, model, "Model sync")
