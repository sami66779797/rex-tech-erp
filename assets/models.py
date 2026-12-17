from datetime import date
from decimal import Decimal

from django.db import models

ZERO = Decimal("0")


class Asset(models.Model):
    """Fixed asset register. For tracking only; depreciation entries come later."""

    class Category(models.TextChoices):
        SOFTWARE = "214", "Software and licences"
        MACHINERY = "224", "Machinery and tools"
        VEHICLES = "225", "Vehicles"
        EQUIPMENT = "226", "Equipment and furniture"

    name = models.CharField(max_length=200)
    category = models.CharField(max_length=3, choices=Category.choices, default=Category.EQUIPMENT)
    purchase_date = models.DateField()
    cost = models.DecimalField(max_digits=14, decimal_places=2)
    useful_life_years = models.PositiveIntegerField(default=5)
    leftover_value = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    location = models.CharField(max_length=120, blank=True)
    serial = models.CharField("serial / plate no", max_length=80, blank=True)
    kept_by = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name

    def value_on(self, on=None):
        """Straight-line: cost minus wear spread evenly over its life, down to the leftover value."""
        on = on or date.today()
        months = max(0, (on.year - self.purchase_date.year) * 12 + on.month - self.purchase_date.month)
        wearable = max(self.cost - self.leftover_value, ZERO)
        total_months = self.useful_life_years * 12
        worn = min(wearable, wearable * months / total_months) if total_months else ZERO
        return (self.cost - worn).quantize(Decimal("0.01"))
