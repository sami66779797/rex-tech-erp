import django.db.models.deletion
from django.db import migrations, models


def text_to_category(apps, schema_editor):
    Item = apps.get_model("stock", "Item")
    Category = apps.get_model("stock", "Category")
    for it in Item.objects.exclude(old_category=""):
        it.category = Category.objects.get_or_create(name=it.old_category.strip()[:80])[0]
        it.save(update_fields=["category"])


def category_to_text(apps, schema_editor):
    Item = apps.get_model("stock", "Item")
    for it in Item.objects.exclude(category=None).select_related("category"):
        it.old_category = it.category.name
        it.save(update_fields=["old_category"])


class Migration(migrations.Migration):
    dependencies = [("stock", "0003_item_height_mm_item_length_mm_item_weight_kg_and_more")]

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True)),
                ("picture", models.ImageField(blank=True, upload_to="categories/",
                                              help_text="Used for every item in this category that has no picture of its own.")),
            ],
            options={"ordering": ["name"], "verbose_name_plural": "categories"},
        ),
        migrations.RenameField("item", "category", "old_category"),
        migrations.AddField(
            model_name="item", name="category",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="items", to="stock.category"),
        ),
        migrations.RunPython(text_to_category, category_to_text),
        migrations.RemoveField("item", "old_category"),
        migrations.AddField(
            model_name="item", name="picture",
            field=models.ImageField(blank=True, upload_to="items/", help_text="Leave empty to use the category's picture."),
        ),
    ]
