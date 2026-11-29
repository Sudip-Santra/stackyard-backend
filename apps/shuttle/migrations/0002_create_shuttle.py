"""Creates the warehouse's single shuttle, parked at the transfer point."""

from django.db import migrations


def create_shuttle(apps, schema_editor):
    Shuttle = apps.get_model("shuttle", "Shuttle")
    Shuttle.objects.get_or_create(
        code="SH-01",
        defaults={"name": "Floor shuttle", "status": "idle", "battery": 82, "position_id": "A1"},
    )


def remove_shuttle(apps, schema_editor):
    apps.get_model("shuttle", "Shuttle").objects.filter(code="SH-01").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("shuttle", "0001_initial"),
        ("warehouse", "0002_create_floor_locations"),
    ]
    operations = [migrations.RunPython(create_shuttle, remove_shuttle)]
