import os

from django.contrib.auth.hashers import identify_hasher
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Create the optional app-only administrator on a fresh demo database."

    def handle(self, **options):
        encoded = os.environ.get("TRINITY_REVIEWER_HASH")
        if not encoded:
            return
        try:
            hasher = identify_hasher(encoded)
            hasher.decode(encoded)
        except (ValueError, TypeError, AssertionError, KeyError):
            raise CommandError("Invalid reviewer password hash.") from None
        account, created = User.objects.get_or_create(
            username="trinity_reviewer",
            defaults={"role": "admin", "first_name": "Admin", "password": encoded},
        )
        if not created and account.role != "admin":
            raise CommandError("Reviewer username is already in use. No permissions changed.")
        if created:
            self.stdout.write("TrinityEd app administrator initialized.")
