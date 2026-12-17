from datetime import timedelta
from decimal import Decimal

from django.db import models

ZERO = Decimal("0")


class Staff(models.Model):
    class Kind(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        DAILY = "daily", "Daily worker"

    name = models.CharField(max_length=120)
    role = models.CharField(max_length=120, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.MONTHLY)
    daily_rate = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    account = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.SET_NULL, verbose_name="pay account",
        help_text="Leave empty: a pay account under 421 Staff pay due is created for this person when you save.",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "staff"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.account_id:
            from ledger.models import Account

            self.account = Account.objects.create(name=self.name, group="employee")
        super().save(*args, **kwargs)


class Project(models.Model):
    """A customer project or job. Follow-up only: it never posts to the accounts.

    Actual revenue and cost come from journal lines whose documents carry this project.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        ON_HOLD = "on_hold", "On hold"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    customer = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.SET_NULL, limit_choices_to={"is_main": False}
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    start = models.DateField(null=True, blank=True)
    due = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    def planned(self):
        rev = sum((l.qty * l.price for l in self.plan_lines.all()), ZERO)
        cost = sum((l.qty * l.cost for l in self.plan_lines.all()), ZERO)
        return {"revenue": rev, "cost": cost, "profit": rev - cost}

    def actual(self):
        from ledger.models import JournalLine

        rev = cost = ZERO
        for l in JournalLine.objects.filter(project=self).select_related("account"):
            if l.account.code.startswith("7"):
                rev += l.credit - l.debit
            elif l.account.code.startswith("6"):
                cost += l.debit - l.credit
        return {"revenue": rev, "cost": cost, "profit": rev - cost}

    def percent_done(self):
        tasks = list(self.tasks.all())
        days = sum(max(t.days, 1) for t in tasks)
        return round(sum(max(t.days, 1) * t.percent_done for t in tasks) / days) if days else 0


class PlanLine(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="plan_lines")
    item = models.ForeignKey("stock.Item", null=True, blank=True, on_delete=models.SET_NULL)
    description = models.CharField(max_length=200, blank=True)
    qty = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal("1"))
    price = models.DecimalField("sale price", max_digits=14, decimal_places=2, default=ZERO)
    cost = models.DecimalField("our cost", max_digits=14, decimal_places=2, default=ZERO)


class Task(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"
        ON_HOLD = "on_hold", "On hold"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    name = models.CharField(max_length=200)
    assigned_to = models.ForeignKey(Staff, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    start = models.DateField()
    days = models.PositiveIntegerField(default=1)
    due = models.DateField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NOT_STARTED)
    percent_done = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["start", "id"]

    def save(self, *args, **kwargs):
        self.days = max(self.days or 1, 1)
        if not self.due or self.due < self.start:
            self.due = self.start + timedelta(days=self.days - 1)
        else:
            self.days = (self.due - self.start).days + 1
        if self.status == self.Status.DONE:
            self.percent_done = 100
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name
