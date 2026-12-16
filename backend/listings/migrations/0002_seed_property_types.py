from django.db import migrations

TYPES = [
    ("house", "residential", "House", 1),
    ("hostel_room", "residential", "Hostel room", 2),
    ("flat", "residential", "Flat", 3),
    ("shop", "commercial", "Shop", 10),
]


def add_types(apps, schema_editor):
    PropertyType = apps.get_model("listings", "PropertyType")
    for code, category, name, order in TYPES:
        PropertyType.objects.update_or_create(code=code, defaults={"category": category, "name": name, "sort_order": order})


def remove_types(apps, schema_editor):
    apps.get_model("listings", "PropertyType").objects.filter(code__in=[t[0] for t in TYPES]).delete()


class Migration(migrations.Migration):
    dependencies = [("listings", "0001_initial")]
    operations = [migrations.RunPython(add_types, remove_types)]
