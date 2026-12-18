from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

ZERO = Decimal("0")


class AccountGroup(models.TextChoices):
    CUSTOMER = "customer", "Customers"
    SUPPLIER = "supplier", "Suppliers"
    CASH = "cash", "Cash boxes"
    BANK = "bank", "Banks"
    EMPLOYEE = "employee", "Employees"
    ASSET = "asset", "Fixed assets"
    STOCK = "stock", "Stock"
    INCOME = "income", "Income"
    EXPENSE = "expense", "Expenses"
    CAPITAL = "capital", "Capital"
    OTHER = "other", "Other"


class Account(models.Model):
    """One line of the chart of accounts.

    Main accounts are 3-digit headings taken from the Lebanese plan (411 Customers).
    Sub-accounts are where amounts are posted: main code + 4-digit counter (4110002).
    Customers, suppliers, cash boxes, banks and staff are all sub-accounts.
    """

    group = models.CharField(
        "account type", max_length=20, choices=AccountGroup.choices, default=AccountGroup.CUSTOMER,
        help_text="Pick the type (customer, supplier, cash box...). The main account and the code are then filled in for you.",
    )
    code = models.CharField(
        max_length=10, unique=True, blank=True,
        help_text="Leave empty: it is made automatically from the main account (e.g. 411 + 0003 = 4110003).",
    )
    name = models.CharField(max_length=200)
    is_main = models.BooleanField(
        "main account (heading)", default=False,
        help_text="Tick only to add a new 3-digit heading. Customers, suppliers, cash boxes and staff are never main accounts.",
    )
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children",
        limit_choices_to={"is_main": True}, verbose_name="main account",
        help_text="Filled from the account type if left empty. Change it only for a different heading (e.g. 512 Banks).",
    )
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=250, blank=True)
    contact = models.CharField(max_length=120, blank=True)
    payment_days = models.PositiveIntegerField(
        default=0, help_text="Days the customer or supplier has to pay. Sets the invoice due date.")
    credit_limit = models.DecimalField(
        max_digits=14, decimal_places=2, default=ZERO, help_text="USD. The to-do list warns when a customer owes more.")
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def account_class(self):
        return self.code[:1]

    def fill_defaults(self):
        """Pick the main account from the type and the next free code, when left empty."""
        from .posting_map import GROUP_DEFAULT_MAIN

        if self.is_main:
            return
        if not self.parent_id and self.group in GROUP_DEFAULT_MAIN:
            self.parent = Account.objects.filter(code=GROUP_DEFAULT_MAIN[self.group], is_main=True).first()
        if self.parent_id:
            self.group = self.parent.group
        if self.parent_id and not self.code:
            self.code = Account.next_code(self.parent.code)

    def clean(self):
        self.fill_defaults()
        if self.is_main:
            if not (len(self.code) == 3 and self.code.isdigit() and self.code[0] in "1234567"):
                raise ValidationError({"code": "A main account code is 3 digits starting with its class (1 to 7)."})
            if self.parent_id:
                raise ValidationError({"parent": "A main account has no parent."})
        else:
            if not self.parent_id:
                raise ValidationError({"parent": "Choose the main account this sub-account sits under."})
            if not (len(self.code) == 7 and self.code.isdigit() and self.code.startswith(self.parent.code)):
                raise ValidationError({"code": f"Sub-account code must be {self.parent.code} followed by 4 digits."})

    def save(self, *args, **kwargs):
        self.fill_defaults()
        super().save(*args, **kwargs)

    @classmethod
    def next_code(cls, main_code):
        """Next free sub-account code under a main account, e.g. 4110004."""
        codes = cls.objects.filter(code__startswith=main_code, is_main=False).values_list("code", flat=True)
        counters = [int(c[3:]) for c in codes if len(c) == 7 and c[3:].isdigit()]
        return f"{main_code}{(max(counters) + 1) if counters else 1:04d}"

    def balance(self, upto=None):
        """Debit minus credit. For a main account, the sum of its sub-accounts."""
        lines = JournalLine.objects.all()
        if self.is_main:
            lines = lines.filter(account__code__startswith=self.code)
        else:
            lines = lines.filter(account=self)
        if upto:
            lines = lines.filter(entry__date__lte=upto)
        agg = lines.aggregate(d=models.Sum("debit"), c=models.Sum("credit"))
        return (agg["d"] or ZERO) - (agg["c"] or ZERO)


class BusinessLine(models.TextChoices):
    RETAIL = "retail", "Retail"
    MANUFACTURING = "manufacturing", "Manufacturing"
    SERVICES = "services", "Services"
    PROJECTS = "projects", "Projects"
    NONE = "", "General"


class JournalEntry(models.Model):
    date = models.DateField()
    number = models.CharField(max_length=20, blank=True)
    memo = models.CharField(max_length=250, blank=True)
    document = models.OneToOneField(
        "documents.Document", null=True, blank=True, on_delete=models.CASCADE, related_name="journal_entry"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "id"]
        verbose_name_plural = "journal entries"

    def __str__(self):
        return f"{self.number or self.pk} {self.date}"


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="journal_lines")
    debit = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    memo = models.CharField(max_length=250, blank=True)
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.SET_NULL)
    business_line = models.CharField(max_length=20, choices=BusinessLine.choices, blank=True, default="")

    class Meta:
        ordering = ["entry__date", "entry_id", "id"]

    def __str__(self):
        return f"{self.account.code} Dr {self.debit} Cr {self.credit}"


class CompanySettings(models.Model):
    """Single row of company-wide settings."""

    name = models.CharField(max_length=120, default="REX TECH")
    address = models.CharField(max_length=200, blank=True, help_text="Printed under the logo on invoices and vouchers.")
    phone = models.CharField(max_length=60, blank=True)
    email = models.CharField(max_length=120, blank=True)
    print_footer = models.CharField(
        max_length=250, blank=True, help_text="Printed at the bottom of invoices, e.g. 'Goods sold are not returned after 7 days'.")
    lock_date = models.DateField(
        null=True, blank=True, help_text="Documents dated on or before this date can't be posted, changed or deleted."
    )

    class Meta:
        verbose_name_plural = "company settings"

    def __str__(self):
        return self.name

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
