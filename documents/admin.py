from django.contrib import admin, messages
from django.core.exceptions import ValidationError

from .models import Allocation, Document, DocumentLine, NumberSeries
from .posting import post, unpost


class LineInline(admin.TabularInline):
    model = DocumentLine
    extra = 1
    autocomplete_fields = ("item", "account")
    fields = ("item", "description", "qty", "price", "discount_pct", "account", "debit", "credit", "memo")


class AllocationInline(admin.TabularInline):
    model = Allocation
    fk_name = "payment"
    extra = 1
    autocomplete_fields = ("invoice",)


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("number", "type", "date", "account", "project", "status", "total_display", "open_display")
    list_filter = ("type", "status")
    search_fields = ("number", "reference", "note", "account__name", "account__code")
    date_hierarchy = "date"
    autocomplete_fields = ("account", "cash_account", "offset_account", "project")
    readonly_fields = ("number", "status", "entry_preview")
    inlines = [LineInline, AllocationInline]
    actions = ["post_selected", "unpost_selected"]
    fieldsets = (
        (None, {"fields": ("type", "number", "status", "date", "due_date", "account", "project", "reference", "note")}),
        ("Invoices", {"fields": ("warehouse", "price_category", "header_discount")}),
        ("Receipts and payments", {"fields": ("cash_account", "amount")}),
        ("Stock in / out", {"fields": ("purpose", "offset_account")}),
        ("Journal entry this document posted", {"fields": ("entry_preview",)}),
    )

    @admin.display(description="Total")
    def total_display(self, obj):
        return f"{obj.total():,.2f}"

    @admin.display(description="Open")
    def open_display(self, obj):
        if obj.type in ("SI", "PI") and obj.status == "posted":
            return f"{obj.open_amount():,.2f}"
        return ""

    @admin.display(description="Lines")
    def entry_preview(self, obj):
        entry = getattr(obj, "journal_entry", None) if obj.pk else None
        if not entry:
            return "Not posted yet."
        from django.utils.html import format_html_join
        return format_html_join(
            "", "<div>{} {} &nbsp; Dr {} &nbsp; Cr {} &nbsp; {}</div>",
            ((l.account.code, l.account.name, l.debit, l.credit, l.memo) for l in entry.lines.select_related("account")),
        )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        doc = form.instance
        if doc.status == Document.Status.POSTED:  # keep the posting in step with edits
            try:
                post(doc)
            except ValidationError as e:
                messages.error(request, f"Saved, but could not re-post: {' '.join(e.messages)}")

    @admin.action(description="Post selected documents")
    def post_selected(self, request, queryset):
        for d in queryset.order_by("date", "pk"):
            try:
                post(d)
            except ValidationError as e:
                messages.error(request, f"{d.number}: {' '.join(e.messages)}")
        messages.success(request, "Done.")

    @admin.action(description="Un-post selected documents")
    def unpost_selected(self, request, queryset):
        for d in queryset.order_by("-date", "-pk"):
            try:
                unpost(d)
            except ValidationError as e:
                messages.error(request, f"{d.number}: {' '.join(e.messages)}")

    def has_delete_permission(self, request, obj=None):
        return obj is None or obj.status == Document.Status.DRAFT


@admin.register(NumberSeries)
class NumberSeriesAdmin(admin.ModelAdmin):
    list_display = ("type", "prefix", "last")
