from decimal import Decimal

from django.conf import settings
from django.db import models, transaction

ZERO = Decimal("0")
CENT = Decimal("0.01")


class DocType(models.TextChoices):
    SALES_INVOICE = "SI", "Sales invoice"
    PURCHASE_INVOICE = "PI", "Purchase invoice"
    RECEIPT = "RV", "Receipt"
    PAYMENT = "PV", "Payment"
    JOURNAL = "JV", "Journal entry"
    STOCK_IN = "AI", "Stock in"
    STOCK_OUT = "AO", "Stock out"
    LANDED_COST = "LC", "Landed cost"
    OPENING = "OB", "Opening balances"


INVOICE_TYPES = {DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE}
VOUCHER_TYPES = {DocType.RECEIPT, DocType.PAYMENT}
STOCK_TYPES = {DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE, DocType.STOCK_IN, DocType.STOCK_OUT,
               DocType.LANDED_COST}


class SplitMethod(models.TextChoices):
    VOLUME = "volume", "By volume (sea freight)"
    WEIGHT = "weight", "By weight (air freight)"
    QUANTITY = "quantity", "By quantity (pieces)"
    VALUE = "value", "By purchase value"
    MANUAL = "manual", "Manual percentages"


class Document(models.Model):
    """Every business document: invoices, vouchers, journal entries, stock in/out.

    Saving keeps it as a draft. `post()` writes its journal entry and stock moves.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    class Purpose(models.TextChoices):
        INTERNAL = "internal", "Used in our services / own use"
        PRODUCTION = "production", "Issued to production"
        WRITE_OFF = "write_off", "Damaged, lost or count difference"
        OPENING = "opening", "Opening stock"
        FINISHED = "finished", "Finished products from production"

    type = models.CharField(max_length=2, choices=DocType.choices)
    purpose = models.CharField(
        max_length=12, choices=Purpose.choices, blank=True,
        help_text="Stock in / out only. Picks the other account for you: internal use goes to 6050003, "
                  "production to 3310001, damage and count differences to 6550001.",
    )
    number = models.CharField(max_length=20, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="documents",
        verbose_name="party",
        help_text="Sales: the customer (empty = Cash customer). Purchases: the supplier. Payments: who you pay, "
                  "a supplier or an expense such as 6250001 Rent or 6310002 Daily wages.",
    )
    cash_account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
        verbose_name="cash box or bank",
        help_text="Receipts and payments only. Empty = 5300001 Main cash box.",
    )
    offset_account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
        verbose_name="other account",
        help_text="Stock in / out only. Filled from the purpose; change it only if you know you need another.",
    )
    warehouse = models.ForeignKey("stock.Warehouse", null=True, blank=True, on_delete=models.PROTECT)
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.SET_NULL,
        help_text="Tag the project this belongs to. Its revenue or cost then shows on the project.")
    price_category = models.PositiveSmallIntegerField(default=1, choices=[(1, "Price 1"), (2, "Price 2")])
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=250, blank=True)
    header_discount = models.DecimalField(
        "invoice discount", max_digits=14, decimal_places=2, default=ZERO, help_text="USD off the whole invoice.")
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO,
                                 help_text="Receipts, payments and landed costs.")
    split_method = models.CharField(
        max_length=10, choices=SplitMethod.choices, blank=True,
        help_text="Landed costs: how the amount is shared over the purchased items.")
    landed_invoices = models.ManyToManyField(
        "self", symmetrical=False, blank=True, related_name="landed_costs",
        help_text="Landed costs: the purchase invoices this freight or fee was paid for.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["type", "number"], condition=~models.Q(number=""), name="unique_number_per_type"
            )
        ]

    def __str__(self):
        return f"{self.number or 'draft ' + self.get_type_display()}"

    def fill_defaults(self):
        """Suggest the accounts and warehouse a document normally uses, when left empty."""
        from ledger.models import Account
        from ledger.posting_map import (
            CASH_CUSTOMER, DEFAULT_CASH, INTERNAL_USE, OPENING_BALANCES, PRODUCTION_WIP, STOCK_ADJUSTMENTS,
        )
        from stock.models import Warehouse

        def A(code):
            return Account.objects.filter(code=code).first()

        if self.type in STOCK_TYPES and not self.warehouse_id:
            self.warehouse = Warehouse.objects.order_by("pk").first()
        if self.type in VOUCHER_TYPES and not self.cash_account_id:
            self.cash_account = A(DEFAULT_CASH)
        if self.type == DocType.SALES_INVOICE and not self.account_id:
            self.account = A(CASH_CUSTOMER)
        if self.type in (DocType.STOCK_IN, DocType.STOCK_OUT):
            if not self.purpose:
                self.purpose = self.Purpose.INTERNAL if self.type == DocType.STOCK_OUT else self.Purpose.OPENING
            if not self.offset_account_id:
                self.offset_account = A({
                    self.Purpose.INTERNAL: INTERNAL_USE, self.Purpose.PRODUCTION: PRODUCTION_WIP,
                    self.Purpose.FINISHED: PRODUCTION_WIP, self.Purpose.OPENING: OPENING_BALANCES,
                }.get(self.purpose, STOCK_ADJUSTMENTS))
        if self.type == DocType.LANDED_COST and not self.split_method:
            self.split_method = SplitMethod.VOLUME
        if self.type in INVOICE_TYPES and not self.due_date and self.account_id:
            from datetime import timedelta
            self.due_date = self.date + timedelta(days=self.account.payment_days or 0)

    def save(self, *args, **kwargs):
        self.fill_defaults()
        if not self.number:
            with transaction.atomic():
                self.number = NumberSeries.next(self.type)
        super().save(*args, **kwargs)

    # ---- totals ----
    def subtotal(self):
        return sum((l.net() for l in self.lines.all()), ZERO)

    def total(self):
        if self.type in INVOICE_TYPES:
            return self.subtotal() - self.header_discount
        if self.type in VOUCHER_TYPES or self.type == DocType.LANDED_COST:
            return self.amount
        if self.type in (DocType.JOURNAL, DocType.OPENING):
            return sum((l.debit for l in self.lines.all()), ZERO)
        return sum((abs(m.value) for m in self.stock_moves.all()), ZERO)

    def paid(self):
        """For invoices: what receipts/payments have settled so far. A cash sale counts as paid."""
        if self.account and self.account.group in ("cash", "bank"):
            return self.total()
        return self.settled_by.filter(payment__status=Document.Status.POSTED).aggregate(
            s=models.Sum("amount"))["s"] or ZERO

    def open_amount(self):
        return self.total() - self.paid()


class DocumentLine(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey("stock.Item", null=True, blank=True, on_delete=models.PROTECT)
    description = models.CharField(max_length=200, blank=True)
    qty = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("1"))
    price = models.DecimalField(max_digits=14, decimal_places=4, default=ZERO, help_text="Sale price or unit cost.")
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    # journal entry lines
    account = models.ForeignKey("ledger.Account", null=True, blank=True, on_delete=models.PROTECT)
    debit = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    memo = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["id"]

    def net(self):
        return (self.qty * self.price * (1 - self.discount_pct / 100)).quantize(CENT)


class LandedShare(models.Model):
    """Manual percentage of a landed cost given to one purchase invoice line."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="landed_shares")
    invoice_line = models.ForeignKey(DocumentLine, on_delete=models.CASCADE, related_name="+")
    percent = models.DecimalField(max_digits=7, decimal_places=3)


class Allocation(models.Model):
    """Part of a receipt or payment that settles a given invoice."""

    payment = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="allocations")
    invoice = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="settled_by")
    amount = models.DecimalField(max_digits=14, decimal_places=2)


class NumberSeries(models.Model):
    type = models.CharField(max_length=2, choices=DocType.choices, unique=True)
    prefix = models.CharField(max_length=6, blank=True)
    last = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name_plural = "number series"

    @classmethod
    def next(cls, doc_type):
        s, _ = cls.objects.select_for_update().get_or_create(type=doc_type, defaults={"prefix": f"{doc_type}-"})
        s.last += 1
        s.save(update_fields=["last"])
        return f"{s.prefix}{s.last:04d}"
