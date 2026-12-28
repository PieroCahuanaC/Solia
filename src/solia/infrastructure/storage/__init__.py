"""Object storage adapters for signed SUNAT XML and CDR artifacts."""

from solia.infrastructure.storage.local_storage import InMemoryFileStorage, LocalDiskFileStorage
from solia.infrastructure.storage.supabase_storage import SupabaseFileStorage

__all__ = [
    "InMemoryFileStorage",
    "LocalDiskFileStorage",
    "SupabaseFileStorage",
]
