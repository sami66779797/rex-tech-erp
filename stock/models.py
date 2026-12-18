from decimal import Decimal

from django.db import models

ZERO = Decimal("0")


class ItemType(models.TextChoices):
    MERCHANDISE = "merch", "Merchandise (resale)"
    RAW = "raw", "Raw material"
    MADE = "made", "Manufactured product"
    SERVICE = "service", "Service"
    PROJECT = "project", "Project work"


STOCKED_TYPES = {ItemType.MERCHANDISE, ItemType.RAW, ItemType.MADE}


class Warehouse(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Category(models.Model):
    """Item group. Its picture is shown for items that have none of their own."""

    name = models.CharField(max_length=80, unique=True)
    picture = models.ImageField(upload_to="categories/", blank=True,
                                help_text="Used for every item in this category that has no picture of its own.")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Item(models.Model):
    """Anything bought or sold. Always counted in single pieces (no packs)."""

    code = models.CharField(max_length=20, unique=True, blank=True,
                            help_text="Leave empty: made automatically from the type (e.g. 3710004).")
    name = models.CharField("description", max_length=200)
    type = models.CharField(
        max_length=10, choices=ItemType.choices, default=ItemType.MERCHANDISE,
        help_text="Decides the sales, stock and cost accounts. An item kept for resale can still be used in "
                  "your own services: issue it with a Stock out, purpose 'Used in our services'.")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    picture = models.ImageField(upload_to="items/", blank=True,
                                help_text="Leave empty to use the category's picture.")
    unit = models.CharField(max_length=20, blank=True, default="pc")
    price1 = models.DecimalField("price 1 (retail)", max_digits=14, decimal_places=2, default=ZERO)
    price2 = models.DecimalField("price 2 (wholesale)", max_digits=14, decimal_places=2, default=ZERO)
    min_stock = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    barcode = models.CharField(max_length=50, blank=True)
    length_mm = models.DecimalField("package length (mm)", max_digits=9, decimal_places=1, default=ZERO,
                                    help_text="Outside size of one piece as shipped. Used to share sea freight by volume.")
    width_mm = models.DecimalField("package width (mm)", max_digits=9, decimal_places=1, default=ZERO)
    height_mm = models.DecimalField("package height (mm)", max_digits=9, decimal_places=1, default=ZERO)
    weight_kg = models.DecimalField("package weight (kg)", max_digits=10, decimal_places=3, default=ZERO,
                                    help_text="Gross weight of one piece as shipped. Used to share air freight by weight.")
    supplier = models.ForeignKey(
        "ledger.Account", null=True, blank=True, on_delete=models.SET_NULL, limit_choices_to={"group": "supplier"}
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} {self.name}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = Item.next_code(self.type)
        super().save(*args, **kwargs)

    @property
    def picture_url(self):
        """Own picture, else the category's, else empty."""
        if self.picture:
            return self.picture.url
        if self.category_id and self.category.picture:
            return self.category.picture.url
        return ""

    @property
    def volume_m3(self):
        return self.length_mm * self.width_mm * self.height_mm / Decimal(1_000_000_000)

    @property
    def is_stocked(self):
        return self.type in STOCKED_TYPES

    @classmethod
    def next_code(cls, item_type):
        from ledger.posting_map import ITEM_TYPES

        prefix = ITEM_TYPES[item_type]["prefix"]
        codes = cls.objects.filter(code__startswith=prefix).values_list("code", flat=True)
        counters = [int(c[3:]) for c in codes if len(c) == 7 and c[3:].isdigit()]
        return f"{prefix}{(max(counters) + 1) if counters else 1:04d}"

    def on_hand(self, warehouse=None):
        moves = self.moves.all()
        if warehouse:
            moves = moves.filter(warehouse=warehouse)
        return moves.aggregate(q=models.Sum("qty"))["q"] or ZERO

    def stock_value(self):
        return self.moves.aggregate(v=models.Sum("value"))["v"] or ZERO

    def average_cost(self):
        q = self.on_hand()
        return (self.stock_value() / q) if q > 0 else ZERO


class StockMove(models.Model):
    """One movement of stock in (+qty) or out (-qty), written by a posted document."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="moves")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    date = models.DateField()
    qty = models.DecimalField(max_digits=14, decimal_places=3)
    value = models.DecimalField(max_digits=14, decimal_places=2, help_text="Cost value, signed like qty.")
    document = models.ForeignKey("documents.Document", on_delete=models.CASCADE, related_name="stock_moves")

    class Meta:
        ordering = ["date", "document_id", "id"]
