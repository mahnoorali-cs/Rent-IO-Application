from django.db import migrations

PLANS = [
    # kind, code, name, price (PKR), days, shown in suggestions
    ("listing_fee", "listing_fee", "Listing fee", 500, None, False),
    ("boost", "boost_7d", "7 days", 300, 7, False),
    ("boost", "boost_15d", "15 days", 550, 15, False),
    ("boost", "boost_30d", "30 days", 1000, 30, True),
]


def add_plans(apps, schema_editor):
    PricingPlan = apps.get_model("billing", "PricingPlan")
    for kind, code, name, price, days, suggested in PLANS:
        PricingPlan.objects.update_or_create(code=code, defaults={
            "kind": kind, "name": name, "price": price, "duration_days": days, "shown_in_suggestions": suggested})


def remove_plans(apps, schema_editor):
    apps.get_model("billing", "PricingPlan").objects.filter(code__in=[p[1] for p in PLANS]).delete()


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [migrations.RunPython(add_plans, remove_plans)]
