from datetime import date
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase

from ledger.models import Account, CompanySettings, JournalLine
from projects.models import Project
from stock.models import Item, StockMove, Warehouse

from .demo import load_demo
from .models import Allocation, Document, DocumentLine, DocType, LandedShare
from .posting import post, repost_all, unpost


def bal(code):
    return Account.objects.get(code=code).balance()


def group_total(group):
    return sum((a.balance() for a in Account.objects.filter(group=group, is_main=False)), D(0))


class DemoCompanyTests(TestCase):
    """The sample company must give exactly the figures the clickable draft shows."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_chart", verbosity=0)
        load_demo()

    def test_draft_figures(self):
        self.assertEqual(group_total("cash") + group_total("bank"), D("13998.00"))
        self.assertEqual(group_total("customer"), D("2903.00"))
        self.assertEqual(-group_total("supplier"), D("730.00"))
        self.assertEqual(StockMove.objects.aggregate(v=Sum("value"))["v"], D("1155.40"))
        profit = -sum((a.balance() for a in Account.objects.filter(is_main=False, code__regex=r"^[67]")), D(0))
        self.assertEqual(profit, D("2326.40"))

    def test_trial_balance_balances(self):
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])

    def test_sales_invoice_entry(self):
        si = Document.objects.get(type="SI", number="SI-0001")
        lines = {(l.account.code, l.business_line): (l.debit, l.credit) for l in si.journal_entry.lines.all()}
        self.assertEqual(lines[("4110002", "")], (D("903.00"), D("0")))
        self.assertEqual(lines[("6050001", "retail")][0] + D(0), D("45.00"))  # last cogs line (PLA)
        disc = si.journal_entry.lines.filter(account__code="7090001").aggregate(s=Sum("debit"))["s"]
        self.assertEqual(disc, D("10.00"))
        self.assertEqual(si.open_amount(), D("403.00"))

    def test_cash_sale_is_paid(self):
        self.assertEqual(Document.objects.get(number="SI-0002").open_amount(), D("0"))

    def test_project_actuals_and_plan(self):
        p = Project.objects.get(code="J001")
        self.assertEqual(p.actual(), {"revenue": D("2500.00"), "cost": D("150.00"), "profit": D("2350.00")})
        self.assertEqual(p.planned()["revenue"], D("4652.00"))
        self.assertEqual(p.percent_done(), 38)

    def test_repost_all_is_stable(self):
        before = list(JournalLine.objects.values_list("account__code", "debit", "credit").order_by("id"))
        repost_all()
        after = list(JournalLine.objects.values_list("account__code", "debit", "credit").order_by("id"))
        self.assertEqual(sorted(before), sorted(after))


class PostingRuleTests(TestCase):
    def setUp(self):
        call_command("seed_chart", verbosity=0)
        self.wh = Warehouse.objects.get(code="MAIN")
        self.cust = Account.objects.create(code="4110002", name="C", parent=Account.objects.get(code="411"))
        self.sup = Account.objects.create(code="4010001", name="S", parent=Account.objects.get(code="401"))
        self.item = Item.objects.create(code="3710001", name="Printer", type="merch")

    def doc(self, type, d, lines=(), **kw):
        x = Document.objects.create(type=type, date=d, warehouse=self.wh, **kw)
        for l in lines:
            DocumentLine.objects.create(document=x, **l)
        return x

    def test_backdated_purchase_fixes_later_cost(self):
        p1 = self.doc("PI", date(2026, 1, 10), account=self.sup, lines=[dict(item=self.item, qty=2, price=100)])
        post(p1)
        s = self.doc("SI", date(2026, 1, 20), account=self.cust, lines=[dict(item=self.item, qty=3, price=300)])
        post(s)  # sells 3 with only 2 in stock: cost uses the average of what exists
        p0 = self.doc("PI", date(2026, 1, 5), account=self.sup, lines=[dict(item=self.item, qty=2, price=160)])
        post(p0)  # back-dated: average at the sale becomes (320+200)/4 = 130
        s.refresh_from_db()
        cost = s.journal_entry.lines.get(account__code="6050001").debit
        self.assertEqual(cost, D("390.00"))
        self.assertEqual(self.item.on_hand(), D("1"))

    def test_unbalanced_journal_refused(self):
        j = self.doc("JV", date(2026, 1, 1), lines=[dict(account=Account.objects.get(code="5300001"), debit=10),
                                                   dict(account=Account.objects.get(code="1010001"), credit=9)])
        with self.assertRaises(ValidationError):
            post(j)

    def test_main_account_refused(self):
        r = self.doc("RV", date(2026, 1, 1), account=Account.objects.get(code="411"),
                     cash_account=Account.objects.get(code="5300001"), amount=5)
        with self.assertRaises(ValidationError):
            post(r)

    def test_over_allocation_refused(self):
        s = self.doc("SI", date(2026, 1, 1), account=self.cust,
                     lines=[dict(item=Item.objects.create(code="7130001", name="Svc", type="service"),
                                 qty=1, price=50)])
        post(s)
        r = self.doc("RV", date(2026, 1, 2), account=self.cust,
                     cash_account=Account.objects.get(code="5300001"), amount=80)
        Allocation.objects.create(payment=r, invoice=s, amount=60)
        with self.assertRaises(ValidationError):
            post(r)

    def test_lock_date(self):
        cs = CompanySettings.get()
        cs.lock_date = date(2026, 1, 31)
        cs.save()
        p = self.doc("PI", date(2026, 1, 10), account=self.sup, lines=[dict(item=self.item, qty=1, price=1)])
        with self.assertRaises(ValidationError):
            post(p)

    def test_unpost_blocked_when_settled_then_allowed(self):
        s = self.doc("SI", date(2026, 2, 1), account=self.cust, lines=[dict(item=self.item, qty=0.5, price=10)])
        post(s)
        r = self.doc("RV", date(2026, 2, 2), account=self.cust,
                     cash_account=Account.objects.get(code="5300001"), amount=5)
        Allocation.objects.create(payment=r, invoice=s, amount=5)
        post(r)
        with self.assertRaises(ValidationError):
            unpost(s)
        unpost(r)
        unpost(s)
        self.assertFalse(JournalLine.objects.exists())

    def test_numbering_and_codes(self):
        a = self.doc("SI", date(2026, 1, 1), account=self.cust)
        b = self.doc("SI", date(2026, 1, 1), account=self.cust)
        self.assertEqual((a.number, b.number), ("SI-0001", "SI-0002"))
        self.assertEqual(Account.next_code("411"), "4110003")
        self.assertEqual(Item.next_code("merch"), "3710002")


class EasyEntryTests(TestCase):
    def setUp(self):
        call_command("seed_chart", verbosity=0)

    def test_account_code_from_type(self):
        c1 = Account.objects.create(name="New customer", group="customer")
        c2 = Account.objects.create(name="Another", group="customer")
        s = Account.objects.create(name="New supplier", group="supplier")
        self.assertEqual((c1.code, c2.code, s.code), ("4110002", "4110003", "4010001"))
        self.assertEqual(c1.parent.code, "411")
        c3 = Account(name="Via form", group="customer")
        c3.full_clean()
        self.assertEqual(c3.code, "4110004")

    def test_staff_gets_pay_account(self):
        from projects.models import Staff
        st = Staff.objects.create(name="Ali")
        self.assertEqual(st.account.code, "4210002")
        self.assertEqual(st.account.group, "employee")

    def test_item_code_and_document_defaults(self):
        it = Item.objects.create(name="PLA black", type="merch")
        self.assertEqual(it.code, "3710001")
        rv = Document.objects.create(type="RV", date=date(2026, 1, 1))
        self.assertEqual(rv.cash_account.code, "5300001")
        si = Document.objects.create(type="SI", date=date(2026, 1, 1))
        self.assertEqual((si.account.code, si.warehouse.code), ("4110001", "MAIN"))

    def test_internal_use_of_resale_stock(self):
        it = Item.objects.create(name="PLA black", type="merch")
        sup = Account.objects.create(name="S", group="supplier")
        pi = Document.objects.create(type="PI", date=date(2026, 1, 1), account=sup)
        DocumentLine.objects.create(document=pi, item=it, qty=10, price=9)
        post(pi)
        use = Document.objects.create(type="AO", date=date(2026, 1, 2))  # purpose defaults to internal use
        DocumentLine.objects.create(document=use, item=it, qty=2)
        post(use)
        self.assertEqual(use.offset_account.code, "6050003")
        line = use.journal_entry.lines.get(account__code="6050003")
        self.assertEqual((line.debit, line.business_line), (D("18.00"), "services"))
        self.assertEqual(it.on_hand(), D("8"))


class LandedCostTests(TestCase):
    """sami's example: 10 filament rolls and 2 printers, 300 USD sea freight shared by volume."""

    def setUp(self):
        call_command("seed_chart", verbosity=0)
        self.sup = Account.objects.create(name="Shenzhen supplier", group="supplier")
        self.fwd = Account.objects.create(name="Sea freight forwarder", group="supplier")
        self.fil = Item.objects.create(name="Filament roll", type="merch", length_mm=70, width_mm=200, height_mm=200,
                                       weight_kg=D("1.3"))
        self.prn = Item.objects.create(name="3D printer", type="merch", length_mm=340, width_mm=400, height_mm=620,
                                       weight_kg=D("14"))
        self.pi = Document.objects.create(type="PI", date=date(2026, 3, 1), account=self.sup)
        DocumentLine.objects.create(document=self.pi, item=self.fil, qty=10, price=5)
        DocumentLine.objects.create(document=self.pi, item=self.prn, qty=2, price=250)
        post(self.pi)

    def lc(self, method, amount=300, invoices=None, d=date(2026, 3, 10)):
        x = Document.objects.create(type="LC", date=d, account=self.fwd, amount=amount, split_method=method,
                                    note="Sea freight")
        x.landed_invoices.set(invoices or [self.pi])
        return x

    def test_volume_split_raises_unit_cost(self):
        self.assertEqual(self.fil.volume_m3, D("0.0028"))
        post(self.lc("volume"))
        # total volume 10*0.0028 + 2*0.08432 = 0.19664 m3 -> 300/0.19664 per m3
        fil_share = D(300) * D("0.028") / D("0.19664")
        self.assertAlmostEqual(float(self.fil.average_cost()), float((50 + fil_share) / 10), places=2)
        self.assertEqual(self.fil.stock_value() + self.prn.stock_value(), D("850.00"))
        self.assertEqual(Account.objects.get(code=self.fwd.code).balance(), D("-300.00"))

    def test_volume_share_matches_example_rate(self):
        # sami's numbers: 250 USD per m3 makes one 0.0028 m3 roll cost 0.70 more
        lc = self.lc("volume")
        lc.amount = D("49.16")  # 0.19664 m3 * 250 USD/m3
        lc.save()
        post(lc)
        self.assertEqual(self.fil.stock_value(), D("57.00"))  # 10 rolls at 5.70

    def test_sale_before_landed_cost_gets_full_cost(self):
        si = Document.objects.create(type="SI", date=date(2026, 3, 5), account=Account.objects.get(code="4110001"))
        DocumentLine.objects.create(document=si, item=self.fil, qty=10, price=8)
        post(si)
        post(self.lc("quantity", amount=12))  # 1 USD per piece
        si.refresh_from_db()
        self.assertEqual(si.journal_entry.lines.get(account__code="6050001").debit, D("60.00"))

    def test_manual_and_missing_size(self):
        lc = self.lc("manual")
        for l in self.pi.lines.all():
            LandedShare.objects.create(document=lc, invoice_line=l, percent=20 if l.item == self.fil else 80)
        post(lc)
        self.assertEqual(self.fil.stock_value(), D("110.00"))
        bare = Item.objects.create(name="No size", type="merch")
        pi2 = Document.objects.create(type="PI", date=date(2026, 3, 2), account=self.sup)
        DocumentLine.objects.create(document=pi2, item=bare, qty=1, price=1)
        post(pi2)
        with self.assertRaises(ValidationError):
            post(self.lc("volume", invoices=[pi2]))

    def test_two_invoices_one_shipment_and_unpost_guard(self):
        pi2 = Document.objects.create(type="PI", date=date(2026, 3, 3), account=self.sup)
        DocumentLine.objects.create(document=pi2, item=self.fil, qty=10, price=5)
        post(pi2)
        post(self.lc("quantity", amount=22, invoices=[self.pi, pi2]))
        self.assertEqual(self.fil.stock_value(), D("120.00"))  # 100 + 20 pieces * 1
        with self.assertRaises(ValidationError):
            unpost(self.pi)


class OpeningBalanceTests(TestCase):
    def test_other_side_goes_to_opening_account(self):
        call_command("seed_chart", verbosity=0)
        c = Account.objects.create(name="Old customer", group="customer")
        ob = Document.objects.create(type="OB", date=date(2026, 1, 1))
        DocumentLine.objects.create(document=ob, account=c, debit=1200)
        DocumentLine.objects.create(document=ob, account=Account.objects.get(code="5300001"), debit=800)
        post(ob)
        self.assertEqual(Account.objects.get(code="1210001").balance(), D("-2000.00"))
        self.assertEqual(c.balance(), D("1200.00"))
