"""Sample company used by `manage.py seed_demo` and the tests (same as the clickable draft)."""

from datetime import date
from decimal import Decimal as D

from ledger.models import Account
from projects.models import PlanLine, Project, Staff, Task
from stock.models import Category, Item, Warehouse

from .models import Allocation, Document, DocumentLine, DocType
from .posting import post


def A(code):
    return Account.objects.get(code=code)


def load_demo():
    for code, name, extra in [
        ("4110002", "Tech Hub SARL", dict(phone="01 234 567", credit_limit=D(3000), payment_days=30)),
        ("4110003", "Hamra Café", dict(phone="03 111 222", payment_days=15)),
        ("4010001", "3D Supplies Trading", dict(phone="01 765 432", payment_days=30)),
    ]:
        parent = A(code[:3])
        Account.objects.get_or_create(code=code, defaults=dict(name=name, parent=parent, group=parent.group, **extra))
    items = {}
    for code, name, t, cat, p1, p2, mn in [
        ("3710001", "Elegoo Centauri Carbon 3D printer", "merch", "Printers", 399, 370, 2),
        ("3710002", "Elegoo Rapid PLA white 1kg", "merch", "Filament", 15, 13, 10),
        ("3110001", "PETG filament roll (for production)", "raw", "Filament", 0, 0, 5),
        ("3510001", "Printed phone stand", "made", "Own products", 12, 9, 5),
        ("7130001", "Printer installation and setup", "service", "Services", 40, 40, 0),
        ("7120001", "Shop fit-out works", "project", "Projects", 0, 0, 0),
    ]:
        items[code] = Item.objects.get_or_create(
            code=code, defaults=dict(name=name, type=t, category=Category.objects.get_or_create(name=cat)[0] if cat else None, price1=p1, price2=p2, min_stock=mn))[0]
    wh = Warehouse.objects.get(code="MAIN")
    staff = {n: Staff.objects.get_or_create(name=n, defaults=dict(role=r, kind=k))[0]
             for n, r, k in [("Ali", "Technician", "monthly"), ("Rami", "Designer", "monthly"),
                             ("Site crew", "Daily workers", "daily")]}
    j1 = Project.objects.create(code="J001", name="Hamra Café shop fit-out", customer=A("4110003"),
                                status="in_progress", start=date(2026, 12, 10), due=date(2027, 1, 15),
                                description="Counter, shelving and a 3D-printed sign for the café.")
    for it, desc, qty, price, cost in [("7120001", "Shop fit-out works", 1, 4500, 2600),
                                       ("3510001", "Printed phone stands for counter", 6, 12, D("2.4")),
                                       ("7130001", "Installation and setup", 2, 40, 15)]:
        PlanLine.objects.create(project=j1, item=items[it], description=desc, qty=qty, price=price, cost=cost)
    for name, who, start, days, status in [
        ("Site survey and measurements", "Ali", date(2026, 12, 10), 2, "done"),
        ("Design and customer approval", "Rami", date(2026, 12, 12), 5, "done"),
        ("Counter and shelving build", "Site crew", date(2026, 12, 17), 10, "in_progress"),
        ("Print the café sign", "Rami", date(2026, 12, 22), 4, "not_started"),
        ("Installation and handover", "Ali", date(2027, 1, 5), 5, "not_started"),
    ]:
        Task.objects.create(project=j1, name=name, assigned_to=staff[who], start=start, days=days, status=status,
                            percent_done=30 if status == "in_progress" else 0)

    def doc(type, d, lines=(), allocs=(), **kw):
        x = Document.objects.create(type=type, date=d, warehouse=wh, **kw)
        for l in lines:
            DocumentLine.objects.create(document=x, **l)
        for inv, amt in allocs:
            Allocation.objects.create(payment=x, invoice=inv, amount=amt)
        post(x)
        return x

    I = lambda c, q, p, **k: dict(item=items[c], qty=D(q), price=D(p), **k)
    doc(DocType.JOURNAL, date(2026, 12, 1), note="Opening capital", lines=[
        dict(account=A("5300001"), debit=5000), dict(account=A("5120001"), debit=10000),
        dict(account=A("1010001"), credit=15000)])
    pi = doc(DocType.PURCHASE_INVOICE, date(2026, 12, 2), account=A("4010001"), reference="INV 8812",
             due_date=date(2027, 1, 1), lines=[I("3710001", 5, 260), I("3710002", 30, 9), I("3110001", 20, 8)])
    doc(DocType.STOCK_OUT, date(2026, 12, 5), note="Raw material issued to production",
        offset_account=A("3310001"), lines=[I("3110001", 6, 0)])
    doc(DocType.STOCK_IN, date(2026, 12, 5), note="Phone stands finished",
        offset_account=A("3310001"), lines=[I("3510001", 20, "2.4")])
    si1 = doc(DocType.SALES_INVOICE, date(2026, 12, 8), account=A("4110002"), due_date=date(2027, 1, 7),
              header_discount=10, lines=[I("3710001", 2, 399), I("3710002", 5, 15), I("7130001", 1, 40)])
    doc(DocType.SALES_INVOICE, date(2026, 12, 10), account=A("5300001"), note="Counter sale",
        lines=[I("3510001", 4, 12)])
    doc(DocType.RECEIPT, date(2026, 12, 12), account=A("4110002"), cash_account=A("5300001"), amount=500,
        allocs=[(si1, 500)])
    doc(DocType.PAYMENT, date(2026, 12, 14), account=A("4010001"), cash_account=A("5120001"), amount=1000,
        allocs=[(pi, 1000)])
    doc(DocType.PAYMENT, date(2026, 12, 15), account=A("6250001"), cash_account=A("5300001"), amount=400,
        note="December rent")
    doc(DocType.PAYMENT, date(2026, 12, 16), account=A("6310002"), cash_account=A("5300001"), amount=150,
        project=j1, note="3 daily workers × 2 days × 25")
    doc(DocType.SALES_INVOICE, date(2026, 12, 16), account=A("4110003"), due_date=date(2026, 12, 31), project=j1,
        lines=[I("7120001", 1, 2500, description="Fit-out, first progress bill")])
