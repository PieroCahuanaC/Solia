"""Lightweight Supabase Storage REST adapter implementing FileStoragePort."""

from urllib.parse import quote

import requests


def _normalize_object_path(path: str) -> str:
    """Normalize object path to POSIX-style relative key without leading slashes."""
    normalized = path.replace("\\", "/").lstrip("/")
    if not normalized:
        raise ValueError("Storage object path must be a non-empty relative path.")
    return normalized


class SupabaseFileStorage:
    """Private Supabase Storage bucket adapter using direct REST calls via requests."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "sunat-artifacts",
        timeout_seconds: float = 30.0,
    ) -> None:
        if not supabase_url.strip():
            raise ValueError("supabase_url must be non-empty.")
        if not service_role_key.strip():
            raise ValueError("service_role_key must be non-empty.")
        if not bucket.strip():
            raise ValueError("bucket must be non-empty.")

        self._base_url = supabase_url.rstrip("/")
        self._service_role_key = service_role_key.strip()
        self._bucket = bucket.strip()
        self._timeout_seconds = timeout_seconds

    def _object_url(self, normalized_path: str) -> str:
        encoded_path = quote(normalized_path, safe="/")
        return f"{self._base_url}/storage/v1/object/{self._bucket}/{encoded_path}"

    def _auth_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def save_bytes(self, path: str, content: bytes, content_type: str) -> str:
        """Upload raw bytes to the private Supabase bucket with upsert enabled."""
        normalized_path = _normalize_object_path(path)
        url = self._object_url(normalized_path)
        response = requests.post(
            url,
            data=content,
            headers=self._auth_headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "true",
                }
            ),
            timeout=self._timeout_seconds,
        )
        response.raise_for_status()
        return normalized_path

    def read_bytes(self, path: str) -> bytes:
        """Download raw bytes from the private Supabase bucket."""
        normalized_path = _normalize_object_path(path)
        url = self._object_url(normalized_path)
        response = requests.get(
            url,
            headers=self._auth_headers(),
            timeout=self._timeout_seconds,
        )
        response.raise_for_status()
        return response.content

    def delete_bytes(self, path: str) -> None:
        """Delete an object from the private Supabase bucket (404 treated as idempotent)."""
        normalized_path = _normalize_object_path(path)
        url = self._object_url(normalized_path)
        response = requests.delete(
            url,
            headers=self._auth_headers(),
            timeout=self._timeout_seconds,
        )
        if response.status_code == 404:
            return
        response.raise_for_status()
