from django.contrib import admin

from .models import PlanLine, Project, Staff, Task


class PlanInline(admin.TabularInline):
    model = PlanLine
    extra = 1
    autocomplete_fields = ("item",)


class TaskInline(admin.TabularInline):
    model = Task
    extra = 1
    fields = ("name", "assigned_to", "start", "days", "due", "status", "percent_done")


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "customer", "status", "start", "due", "planned_profit", "actual_profit", "done")
    list_filter = ("status",)
    search_fields = ("code", "name", "customer__name")
    autocomplete_fields = ("customer",)
    inlines = [PlanInline, TaskInline]

    @admin.display(description="Planned profit")
    def planned_profit(self, obj):
        return f"{obj.planned()['profit']:,.2f}"

    @admin.display(description="Actual profit")
    def actual_profit(self, obj):
        return f"{obj.actual()['profit']:,.2f}"

    @admin.display(description="% done")
    def done(self, obj):
        return f"{obj.percent_done()}%"


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "kind", "daily_rate", "account", "active")
    readonly_fields = ("account",)
    list_filter = ("kind", "active")
    search_fields = ("name",)
