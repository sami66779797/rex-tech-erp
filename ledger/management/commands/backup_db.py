import shutil
import sqlite3
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Copy the database (and a zip of item pictures) to BACKUP_DIR (safe while the app is running) and remove copies older than BACKUP_KEEP_DAYS."

    def handle(self, *args, **opts):
        src = settings.DATABASES["default"]["NAME"]
        out_dir = settings.BACKUP_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"rex-erp-{datetime.now():%Y-%m-%d-%H%M}.sqlite3"
        with sqlite3.connect(src) as s, sqlite3.connect(target) as d:
            s.backup(d)
        media = settings.MEDIA_ROOT
        if media.exists() and any(media.iterdir()):
            shutil.make_archive(str(out_dir / f"rex-erp-pictures-{datetime.now():%Y-%m-%d-%H%M}"), "zip", media)
        cutoff = datetime.now() - timedelta(days=settings.BACKUP_KEEP_DAYS)
        for old in [*out_dir.glob("rex-erp-*.sqlite3"), *out_dir.glob("rex-erp-pictures-*.zip")]:
            if datetime.fromtimestamp(old.stat().st_mtime) < cutoff:
                old.unlink()
        self.stdout.write(self.style.SUCCESS(f"Backup written: {target}"))
