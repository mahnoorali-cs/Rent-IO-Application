"""Nightly job: months whose due date has arrived change from Upcoming to Due.

Run it once a day (Windows Task Scheduler, cron, or Celery beat later):
    python manage.py mark_rent_due
The API already treats such months as due, so missing a night does no harm.
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from rentals.models import InstallmentStatus, RentInstallment


class Command(BaseCommand):
    help = "Mark rent months as due once their due date arrives."

    def handle(self, *args, **options):
        updated = (RentInstallment.objects
                   .filter(status=InstallmentStatus.UPCOMING, due_date__lte=timezone.localdate(), tenancy__status="active")
                   .update(status=InstallmentStatus.DUE, updated_at=timezone.now()))
        self.stdout.write(self.style.SUCCESS(f"{updated} month(s) marked as due."))
