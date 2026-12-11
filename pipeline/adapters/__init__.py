"""Infrastructure adapters. Business rules stay in the AIR and AIRFILE modules."""

from pipeline.adapters.database import select_database
from pipeline.adapters.storage import select_storage

__all__ = ["select_database", "select_storage"]
