from django.contrib import admin
from django.utils.html import format_html

from .models import Category, Item, StockMove, Warehouse


def thumb(url):
    return format_html('<img src="{}" style="height:40px;width:40px;object-fit:cover;border-radius:4px">', url) if url else ""


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("pic", "name", "item_count")
    list_display_links = ("pic", "name")
    search_fields = ("name",)

    @admin.display(description="Picture")
    def pic(self, obj):
        return thumb(obj.picture.url if obj.picture else "")

    @admin.display(description="Items")
    def item_count(self, obj):
        return obj.items.count()


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("code", "name")


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ("pic", "code", "name", "type", "category", "unit", "price1", "price2", "on_hand_display", "avg_cost_display")
    list_filter = ("type", "category", "active")
    list_display_links = ("pic", "code", "name")
    search_fields = ("code", "name", "barcode")
    list_select_related = ("category",)

    @admin.display(description="Picture")
    def pic(self, obj):
        return thumb(obj.picture_url)

    @admin.display(description="On hand")
    def on_hand_display(self, obj):
        return f"{obj.on_hand():,.3f}".rstrip("0").rstrip(".") if obj.is_stocked else "–"

    @admin.display(description="Avg cost")
    def avg_cost_display(self, obj):
        return f"{obj.average_cost():,.2f}" if obj.is_stocked else "–"

    def get_changeform_initial_data(self, request):
        data = super().get_changeform_initial_data(request)
        data.setdefault("code", Item.next_code(request.GET.get("type", "merch")))
        return data


@admin.register(StockMove)
class StockMoveAdmin(admin.ModelAdmin):
    list_display = ("date", "item", "warehouse", "qty", "value", "document")
    list_filter = ("warehouse",)
    search_fields = ("item__code", "item__name", "document__number")
    date_hierarchy = "date"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
