import json
from datetime import date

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
