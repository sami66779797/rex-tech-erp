from django.core.management.base import BaseCommand
from django.db import transaction

from ledger.models import Account, CompanySettings
from ledger.posting_map import DEFAULT_SUB_ACCOUNTS, MAIN_ACCOUNTS
from stock.models import Warehouse


class Command(BaseCommand):
    help = "Create the Lebanese-plan main accounts, the default sub-accounts and the main warehouse. Safe to re-run."

    @transaction.atomic
    def handle(self, *args, **opts):
        made = 0
        mains = {}
        for code, name, group in MAIN_ACCOUNTS:
            a, c = Account.objects.get_or_create(code=code, defaults=dict(name=name, is_main=True, group=group))
            mains[code] = a
            made += c
        for code, name in DEFAULT_SUB_ACCOUNTS:
            parent = mains[code[:3]]
            _, c = Account.objects.get_or_create(
                code=code, defaults=dict(name=name, parent=parent, group=parent.group))
            made += c
        Warehouse.objects.get_or_create(code="MAIN", defaults={"name": "Main store"})
        CompanySettings.get()
        self.stdout.write(self.style.SUCCESS(f"Chart ready ({made} accounts added)."))
