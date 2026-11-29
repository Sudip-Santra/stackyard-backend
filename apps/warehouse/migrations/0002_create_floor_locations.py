"""Creates the fixed 5x5 floor (structural data, not demo data)."""

from django.db import migrations

COLUMNS = ("A", "B", "C", "D", "E")
ROWS = (1, 2, 3, 4, 5)


def create_locations(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.update_or_create(
                code=code,
                defaults={
                    "column": column,
                    "row": row,
                    "kind": "transfer" if code == "A1" else "storage",
                },
            )


def remove_locations(apps, schema_editor):
    apps.get_model("warehouse", "Location").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]
    operations = [migrations.RunPython(create_locations, remove_locations)]
