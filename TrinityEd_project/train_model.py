"""Compatibility entry point for running the Django training command."""
import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "TrinityEd_project.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line([sys.argv[0], "train_risk", *sys.argv[1:]])
