from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Rebuild the two semester classifiers from the verified UCI 697 archive."

    def handle(self, **options):
        from optimize_dropout import train
        from build_lab import build
        from build_monitoring import build as build_monitoring
        from threadpoolctl import threadpool_limits

        try:
            with threadpool_limits(limits=1):
                train()
                build()
                build_monitoring()
        except (OSError, ValueError) as exc:
            raise CommandError(f"Training failed. Check ml_models/uci697.zip and BACKEND.md. {exc}") from exc
        self.stdout.write("Models saved. Run sync_risk_alerts to refresh previously entered snapshots.")
