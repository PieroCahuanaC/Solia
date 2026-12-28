"""Hexagonal port for storing and retrieving immutable XML and CDR artifacts."""

from typing import Protocol


class FileStoragePort(Protocol):
    """Port for durable private object storage of SUNAT XML and CDR documents."""

    def save_bytes(self, path: str, content: bytes, content_type: str) -> str:
        """Store raw bytes at ``path`` and return the canonical stored object path."""
        ...

    def read_bytes(self, path: str) -> bytes:
        """Retrieve raw bytes previously stored at ``path``."""
        ...

    def delete_bytes(self, path: str) -> None:
        """Delete the stored object at ``path`` (used for cleanup/maintenance)."""
        ...
