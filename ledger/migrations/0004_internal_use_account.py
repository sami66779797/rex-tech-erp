from django.db import migrations


def add(apps, schema_editor):
    Account = apps.get_model("ledger", "Account")
    main = Account.objects.filter(code="605", is_main=True).first()
    if main and not Account.objects.filter(code="6050003").exists():
        Account.objects.create(code="6050003", name="Stock used internally (services, own use)",
                               parent=main, group=main.group)


class Migration(migrations.Migration):
    dependencies = [("ledger", "0003_alter_account_code_alter_account_credit_limit_and_more")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
