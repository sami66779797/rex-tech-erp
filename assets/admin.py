from django.contrib import admin

from .models import Asset


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "purchase_date", "cost", "useful_life_years", "value_today", "location", "kept_by")
    list_filter = ("category", "location")
    search_fields = ("name", "serial", "kept_by")

    @admin.display(description="Value today")
    def value_today(self, obj):
        return f"{obj.value_on():,.2f}"
