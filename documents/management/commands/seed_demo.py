from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from documents.demo import load_demo
from documents.models import Document


class Command(BaseCommand):
    help = "Load the sample company (same data as the clickable draft). Only on an empty database."

    @transaction.atomic
    def handle(self, *args, **opts):
        if Document.objects.exists():
            raise CommandError("There are already documents; sample data goes only into an empty company.")
        call_command("seed_chart")
        load_demo()
        self.stdout.write(self.style.SUCCESS("Sample company loaded."))
