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


INVOICE_TYPES = {DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE}
VOUCHER_TYPES = {DocType.RECEIPT, DocType.PAYMENT}
STOCK_TYPES = {DocType.SALES_INVOICE, DocType.PURCHASE_INVOICE, DocType.STOCK_IN, DocType.STOCK_OUT}


class Document(models.Model):
    """Every business document: invoices, vouchers, journal entries, stock in/out.

    Saving keeps it as a draft. `post()` writes its journal entry and stock moves.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    type = models.CharField(max_length=2, choices=DocType.choices)
    number = models.CharField(max_length=20, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="documents",
        help_text="Customer, supplier or other party. For a cash sale, the cash box.",
    )
    cash_account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
        help_text="Receipts and payments: the cash box or bank.",
    )
    offset_account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
        help_text="Stock in/out: the other side of the entry.",
    )
    warehouse = models.ForeignKey("stock.Warehouse", null=True, blank=True, on_delete=models.PROTECT)
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.SET_NULL)
    price_category = models.PositiveSmallIntegerField(default=1, choices=[(1, "Price 1"), (2, "Price 2")])
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=250, blank=True)
    header_discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text="Receipts and payments.")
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

    def save(self, *args, **kwargs):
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
        if self.type in VOUCHER_TYPES:
            return self.amount
        if self.type == DocType.JOURNAL:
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
