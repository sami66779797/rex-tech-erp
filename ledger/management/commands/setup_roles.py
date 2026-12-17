from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

ROLES = {
    # Owner: everything. Accountant: all business data, not users. Sales: sell, collect, read stock.
    "Owner": {"apps": ["ledger", "stock", "documents", "projects", "assets", "auth"], "actions": None},
    "Accountant": {"apps": ["ledger", "stock", "documents", "projects", "assets"], "actions": None},
    "Sales": {
        "apps": ["documents", "projects"], "actions": None,
        "extra": [("ledger", "view_account"), ("ledger", "add_account"), ("ledger", "change_account"),
                  ("stock", "view_item"), ("stock", "view_warehouse")],
    },
}


class Command(BaseCommand):
    help = "Create the Owner, Accountant and Sales user groups with their permissions."

    def handle(self, *args, **opts):
        for name, spec in ROLES.items():
            g, _ = Group.objects.get_or_create(name=name)
            perms = list(Permission.objects.filter(content_type__app_label__in=spec["apps"]))
            for app, codename in spec.get("extra", []):
                perms += list(Permission.objects.filter(content_type__app_label=app, codename=codename))
            g.permissions.set(perms)
            self.stdout.write(f"{name}: {len(perms)} permissions")
        self.stdout.write(self.style.SUCCESS("Roles ready. Give each user a role under Users in the admin."))
