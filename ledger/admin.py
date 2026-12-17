from django.contrib import admin

from .models import Account, CompanySettings, JournalEntry, JournalLine

admin.site.site_header = "REX TECH ERP"
admin.site.site_title = "REX TECH ERP"
admin.site.index_title = "Back office"


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "group", "is_main", "phone", "balance_display", "active")
    list_filter = ("group", "is_main", "active")
    search_fields = ("code", "name", "phone", "contact")
    autocomplete_fields = ("parent",)
    fieldsets = (
        (None, {"fields": ("group", "name", "parent", "code", "active")}),
        ("Contact and terms", {"fields": ("contact", "phone", "email", "address", "payment_days", "credit_limit", "notes")}),
        ("Advanced", {"classes": ("collapse",), "fields": ("is_main",)}),
    )

    @admin.display(description="Balance (Dr +)")
    def balance_display(self, obj):
        return f"{obj.balance():,.2f}"

    def get_changeform_initial_data(self, request):
        data = super().get_changeform_initial_data(request)
        parent = request.GET.get("parent")
        if parent and parent.isdigit():
            main = Account.objects.filter(pk=parent, is_main=True).first()
            if main:
                data["code"] = Account.next_code(main.code)
        return data


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    extra = 0
    can_delete = False
    readonly_fields = ("account", "debit", "credit", "memo", "project", "business_line")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ("date", "number", "memo", "document")
    date_hierarchy = "date"
    search_fields = ("number", "memo")
    inlines = [JournalLineInline]
    readonly_fields = ("date", "number", "memo", "document")

    def has_add_permission(self, request):
        return False  # entries come from documents; manual ones are Journal entry documents


@admin.register(CompanySettings)
class CompanySettingsAdmin(admin.ModelAdmin):
    list_display = ("name", "lock_date")

    def has_add_permission(self, request):
        return not CompanySettings.objects.exists()
