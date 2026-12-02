import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BASE_DIR = Path(__file__).resolve().parents[3]


class ProductionSettingsTests(SimpleTestCase):
    def test_check_deploy_passes(self):
        """`manage.py check --deploy` must report no warnings with production settings."""
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "DJANGO_SECRET_KEY": "x" * 60 + "Yz9!#qWe",
            "DJANGO_ALLOWED_HOSTS": "tasks.example.org",
            "DATABASE_URL": os.environ.get("DATABASE_URL", "postgres://u:p@localhost/db"),
        }
        result = subprocess.run(  # noqa: S603
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
            cwd=BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
