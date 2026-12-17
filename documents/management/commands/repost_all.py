from django.core.management.base import BaseCommand

from documents.posting import repost_all


class Command(BaseCommand):
    help = "Rebuild every journal entry and stock move from the posted documents."

    def handle(self, *args, **opts):
        repost_all()
        self.stdout.write(self.style.SUCCESS("All documents re-posted."))
