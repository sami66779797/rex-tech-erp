import json
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from documents.demo import load_demo
from documents.models import Document


class ScreenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_chart", verbosity=0)
        load_demo()
        cls.user = User.objects.create_user("sami", password="pw-12345678")

    def setUp(self):
        self.client.force_login(self.user)

    def test_pages_open(self):
        si = Document.objects.get(number="SI-0001")
        rv = Document.objects.get(number="RV-0001")
        for url in ["/", "/chart/", "/chart/?group=customer", "/chart/new/", "/chart/4110002/", "/chart/411/",
                    "/chart/4110002/edit/", "/documents/", "/documents/?type=SI", f"/documents/{si.pk}/",
                    f"/documents/{rv.pk}/", f"/documents/{si.pk}/print/", "/documents/new/SI/", "/documents/new/PV/",
                    "/documents/new/JV/", "/documents/new/AO/", "/stock/", "/reports/trial-balance/", "/reports/profit/",
                    "/reports/open-invoices/", "/reports/journal/?from=2026-12-01"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_home_figures(self):
        r = self.client.get("/")
        self.assertContains(r, "13,998.00")
        self.assertContains(r, "2,903.00")

    def test_new_customer_gets_code(self):
        r = self.client.post("/chart/new/", {"group": "customer", "name": "Beirut Print House", "active": "1",
                                             "payment_days": "30", "credit_limit": "0"})
        self.assertEqual(r.status_code, 302)
        self.assertContains(self.client.get("/chart/?group=customer"), "4110004")

    def payload(self, **kw):
        p = {"type": "SI", "date": "2026-12-18", "due_date": "", "account": "4110002", "cash_account": "",
             "offset_account": "", "purpose": "", "project": "", "price_category": 1, "reference": "", "note": "",
             "header_discount": "0", "amount": "0", "lines": [{"item": "3710002", "qty": "2", "price": "15", "discount_pct": "0"}],
             "allocs": []}
        p.update(kw)
        return p

    def test_save_and_post_sales_invoice(self):
        r = self.client.post("/documents/new/SI/", {"payload": json.dumps(self.payload()), "action": "post"})
        self.assertEqual(r.status_code, 302)
        d = Document.objects.get(number="SI-0004")
        self.assertEqual((d.status, d.total()), ("posted", 30))
        self.assertEqual(d.due_date, date(2027, 1, 17))  # 30 payment days

    def test_draft_then_error_kept(self):
        r = self.client.post("/documents/new/SI/", {"payload": json.dumps(self.payload(account="9999999")), "action": "post"})
        self.assertContains(r, "no account with code 9999999")
        self.assertFalse(Document.objects.filter(number="SI-0004").exists())
        r = self.client.post("/documents/new/SI/", {"payload": json.dumps(self.payload()), "action": "draft"})
        self.assertEqual(Document.objects.get(number="SI-0004").status, "draft")

    def test_receipt_with_allocation(self):
        si = Document.objects.get(number="SI-0003")
        p = self.payload(type="RV", account="4110003", cash_account="5300001", amount="1000", lines=[],
                         allocs=[{"invoice": si.pk, "amount": "1000"}])
        self.client.post("/documents/new/RV/", {"payload": json.dumps(p), "action": "post"})
        si.refresh_from_db()
        self.assertEqual(si.open_amount(), 1500)

    def test_preview_does_not_save(self):
        r = self.client.post("/documents/preview/", json.dumps(self.payload()), content_type="application/json")
        lines = r.json()["lines"]
        self.assertEqual(lines[0]["code"], "4110002")
        self.assertEqual(Document.objects.filter(type="SI").count(), 3)

    def test_unpost_and_delete(self):
        p = self.payload()
        self.client.post("/documents/new/SI/", {"payload": json.dumps(p), "action": "post"})
        d = Document.objects.get(number="SI-0004")
        self.client.post(f"/documents/{d.pk}/unpost/")
        d.refresh_from_db()
        self.assertEqual(d.status, "draft")
        self.client.post(f"/documents/{d.pk}/delete/")
        self.assertFalse(Document.objects.filter(pk=d.pk).exists())


class NewDocumentScreenTests(TestCase):
    """Opening balances, landed costs and printing through the web screens."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_chart", verbosity=0)
        cls.user = User.objects.create_user("sami", password="pw-12345678")

    def setUp(self):
        from documents.posting import post
        from documents.models import DocumentLine
        from ledger.models import Account
        from stock.models import Item
        self.client.force_login(self.user)
        self.sup = Account.objects.create(name="Shenzhen supplier", group="supplier")
        self.fwd = Account.objects.create(name="Sea freight forwarder", group="supplier")
        self.fil = Item.objects.create(name="Filament roll", type="merch", length_mm=70, width_mm=200, height_mm=200)
        self.prn = Item.objects.create(name="3D printer", type="merch", length_mm=340, width_mm=400, height_mm=620)
        self.pi = Document.objects.create(type="PI", date=date(2026, 3, 1), account=self.sup)
        self.l1 = DocumentLine.objects.create(document=self.pi, item=self.fil, qty=10, price=5)
        self.l2 = DocumentLine.objects.create(document=self.pi, item=self.prn, qty=2, price=250)
        post(self.pi)

    def save(self, type, payload, then=""):
        return self.client.post(f"/documents/new/{type}/", {"payload": json.dumps(payload), "action": "post", "then": then})

    def test_new_pages_open(self):
        for t in ("LC", "OB"):
            r = self.client.get(f"/documents/new/{t}/")
            self.assertEqual(r.status_code, 200, t)
        self.assertContains(self.client.get("/documents/new/LC/"), self.pi.number)

    def test_landed_cost_from_screen(self):
        r = self.save("LC", {"date": "2026-03-10", "account": self.fwd.code, "amount": "49.16", "split_method": "volume",
                             "landed_invoices": [self.pi.pk]}, then="print")
        lc = Document.objects.get(type="LC")
        self.assertRedirects(r, f"/documents/{lc.pk}/print/?auto=1", fetch_redirect_response=False)
        self.assertEqual(lc.status, "posted")
        self.assertEqual(self.fil.stock_value(), Decimal("57.00"))
        page = self.client.get(f"/documents/{lc.pk}/print/?auto=1")
        self.assertContains(page, "5.7000")
        self.assertContains(page, "setTimeout(print")
        self.assertEqual(self.client.get(f"/documents/{lc.pk}/").status_code, 200)

    def test_landed_cost_manual_percent(self):
        self.save("LC", {"date": "2026-03-10", "account": self.fwd.code, "amount": "100", "split_method": "manual",
                         "landed_invoices": [self.pi.pk], "shares": [{"line": self.l1.pk, "percent": "30"},
                                                                     {"line": self.l2.pk, "percent": "70"}]})
        self.assertEqual(self.fil.stock_value(), Decimal("80.00"))
        self.assertEqual(self.prn.stock_value(), Decimal("570.00"))

    def test_manual_percent_must_total_100(self):
        r = self.save("LC", {"date": "2026-03-10", "account": self.fwd.code, "amount": "100", "split_method": "manual",
                             "landed_invoices": [self.pi.pk], "shares": [{"line": self.l1.pk, "percent": "30"}]})
        self.assertContains(r, "not 100%")
        self.assertFalse(Document.objects.filter(type="LC").exists())

    def test_opening_balances_from_screen(self):
        from ledger.models import Account
        cust = Account.objects.create(name="Old customer", group="customer")
        self.save("OB", {"date": "2026-01-01", "lines": [
            {"account": "5300001", "debit": "1000"}, {"account": cust.code, "debit": "250"},
            {"account": self.sup.code, "credit": "400"}]})
        ob = Document.objects.get(type="OB")
        self.assertEqual(ob.status, "posted")
        self.assertEqual(Account.objects.get(code="1210001").balance(), Decimal("-850.00"))
        page = self.client.get(f"/documents/{ob.pk}/print/")
        self.assertContains(page, "1210001 Opening balances")

    def test_print_receipt_in_words_and_options(self):
        from ledger.models import CompanySettings
        co = CompanySettings.get()
        co.address, co.print_footer = "Beirut, Lebanon", "Thank you for your business"
        co.save()
        pv = self.save("PV", {"date": "2026-03-02", "account": self.sup.code, "cash_account": "5300001",
                              "amount": "1250.50", "allocs": [{"invoice": self.pi.pk, "amount": "550"}]})
        pv = Document.objects.get(type="PV")
        page = self.client.get(f"/documents/{pv.pk}/print/")
        self.assertContains(page, "One thousand two hundred fifty US dollars and 50 cents only.")
        for s in ('data-opt="logo"', 'data-o="logo"', "Beirut, Lebanon", "Thank you for your business", self.pi.number):
            self.assertContains(page, s)
        self.assertContains(self.client.get("/documents/"), f"/documents/{pv.pk}/print/")


class ImportAndPictureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_chart", verbosity=0)
        cls.user = User.objects.create_user("sami", password="pw-12345678")

    def setUp(self):
        import tempfile
        from django.test import override_settings
        self.client.force_login(self.user)
        self.media = tempfile.TemporaryDirectory()
        self.ov = override_settings(MEDIA_ROOT=self.media.name)
        self.ov.enable()

    def tearDown(self):
        self.ov.disable()
        self.media.cleanup()

    def xlsx(self, rows):
        from io import BytesIO
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        wb = load_workbook(BytesIO(self.client.get("/stock/import/template.xlsx").content))
        ws = wb["Items"]
        ws.delete_rows(2)
        for r in rows:
            ws.append(r)
        out = BytesIO()
        wb.save(out)
        return SimpleUploadedFile("items.xlsx", out.getvalue())

    def test_template_downloads(self):
        r = self.client.get("/stock/import/template.xlsx")
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertEqual(self.client.get("/stock/import/").status_code, 200)

    def test_check_then_import_with_quantities(self):
        from stock.models import Item
        row = lambda *a: list(a) + [None] * (16 - len(a))
        f = self.xlsx([
            row(None, "PLA filament black", "Merchandise", "Filament", "pc", 12, 10, 5, None, 200, 200, 70, 1.3, None, 10, 5.7),
            row(None, "Elegoo Neptune 4", None, "Printers", None, 320, 300, 1, None, 400, 340, 620, 14, None, 2, 250),
            row(None, "Printer setup", "Service", None, None, 30),
        ])
        r = self.client.post("/stock/import/", {"step": "check", "file": f, "date": "2026-12-01"})
        self.assertContains(r, "Import 3 items")
        self.assertFalse(Item.objects.exists())
        r = self.client.post("/stock/import/", {"step": "apply", "date": "2026-12-01"})
        self.assertRedirects(r, "/stock/", fetch_redirect_response=False)
        fil = Item.objects.get(name="PLA filament black")
        self.assertEqual((fil.code, fil.category.name, fil.on_hand(), fil.stock_value()), ("3710001", "Filament", 10, Decimal("57.00")))
        self.assertEqual(Item.objects.get(name="Printer setup").type, "service")
        ai = Document.objects.get(type="AI")
        self.assertEqual((ai.status, ai.date, ai.purpose), ("posted", date(2026, 12, 1), "opening"))
        # second import of the same file updates, does not duplicate
        f2 = self.xlsx([row(fil.code, "PLA filament black", None, None, None, 13)])
        self.client.post("/stock/import/", {"step": "check", "file": f2})
        self.client.post("/stock/import/", {"step": "apply"})
        fil.refresh_from_db()
        self.assertEqual((Item.objects.count(), fil.price1, fil.price2, fil.on_hand()), (3, Decimal("13.00"), Decimal("10.00"), 10))

    def test_bad_rows_block_import(self):
        row = lambda *a: list(a) + [None] * (16 - len(a))
        f = self.xlsx([row(None, "", "Merchandise"), row(None, "X", "Gadget"), row(None, "Y", None, None, None, None, None, None, None, None, None, None, None, None, 4)])
        r = self.client.post("/stock/import/", {"step": "check", "file": f})
        self.assertContains(r, "Description is empty")
        self.assertContains(r, "Unknown type")
        self.assertContains(r, "needs a unit cost")
        self.assertNotContains(r, "Import 3 items")
        r = self.client.post("/stock/import/", {"step": "apply"})
        self.assertContains(r, "Check the file again")

    def test_picture_falls_back_to_category(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from stock.models import Category, Item

        def png(name):
            b = BytesIO()
            Image.new("RGB", (8, 8), "yellow").save(b, "PNG")
            return SimpleUploadedFile(name, b.getvalue(), content_type="image/png")
        cat = Category.objects.create(name="Filament")
        a = Item.objects.create(name="Roll A", category=cat)
        b = Item.objects.create(name="Roll B", category=cat)
        c = Item.objects.create(name="Loose part")
        self.assertEqual(a.picture_url, "")
        r = self.client.post("/stock/import/", {"step": "pictures", "pictures": [png("Filament.png"), png(f"{b.code}.png"), png("nobody.png")]})
        self.assertContains(r, "2 pictures saved")
        self.assertContains(r, "nobody.png")
        a.refresh_from_db(); b.refresh_from_db(); c.refresh_from_db()
        self.assertIn("categories/", a.picture_url)
        self.assertIn("items/", b.picture_url)
        self.assertEqual(c.picture_url, "")
        self.assertEqual(self.client.get("/" + a.picture_url.lstrip("/")).status_code, 200)
        self.assertContains(self.client.get("/stock/"), a.picture_url)
