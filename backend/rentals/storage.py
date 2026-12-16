"""Private file storage for rent receipts.

Files here are never served at a public URL; they are downloaded only through
GET /rent-payments/{id}/receipt/, which checks the user is the landlord or tenant.
Configured as STORAGES["private"] in settings (swap for a private S3/R2 bucket in production).
"""
from django.core.files.storage import storages
from django.utils.functional import LazyObject


class PrivateStorage(LazyObject):
    def _setup(self):
        self._wrapped = storages["private"]


private_storage = PrivateStorage()


def get_private_storage():
    return private_storage
