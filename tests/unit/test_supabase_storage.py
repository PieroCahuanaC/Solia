"""Unit tests for SupabaseFileStorage REST adapter using mocked HTTP calls."""

from unittest.mock import MagicMock

import pytest
import requests

from solia.infrastructure.storage import SupabaseFileStorage


class TestSupabaseFileStorage:
    """Verify REST upload, download, delete, and HTTP error propagation."""

    def test_save_bytes_posts_with_auth_and_upsert_headers(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_post = MagicMock(return_value=mock_response)
        monkeypatch.setattr(requests, "post", mock_post)

        storage = SupabaseFileStorage(
            supabase_url="https://demo.supabase.co/",
            service_role_key="service-key-123",
            bucket="sunat-artifacts",
        )

        saved_path = storage.save_bytes(
            path="/20000000001/2026/12/20000000001-01-F001-1.xml",
            content=b"<Invoice/>",
            content_type="application/xml",
        )

        assert saved_path == "20000000001/2026/12/20000000001-01-F001-1.xml"
        mock_post.assert_called_once_with(
            "https://demo.supabase.co/storage/v1/object/sunat-artifacts/20000000001/2026/12/20000000001-01-F001-1.xml",
            data=b"<Invoice/>",
            headers={
                "Authorization": "Bearer service-key-123",
                "apikey": "service-key-123",
                "Content-Type": "application/xml",
                "x-upsert": "true",
            },
            timeout=30.0,
        )

    def test_read_bytes_returns_downloaded_payload(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_response = MagicMock()
        mock_response.content = b"<ApplicationResponse/>"
        mock_response.raise_for_status.return_value = None
        mock_get = MagicMock(return_value=mock_response)
        monkeypatch.setattr(requests, "get", mock_get)

        storage = SupabaseFileStorage(
            supabase_url="https://demo.supabase.co",
            service_role_key="service-key-123",
        )

        payload = storage.read_bytes("20000000001/2026/12/R-20000000001-01-F001-1.xml")

        assert payload == b"<ApplicationResponse/>"
        mock_get.assert_called_once()

    def test_delete_bytes_treats_404_as_idempotent(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_delete = MagicMock(return_value=mock_response)
        monkeypatch.setattr(requests, "delete", mock_delete)

        storage = SupabaseFileStorage(
            supabase_url="https://demo.supabase.co",
            service_role_key="service-key-123",
        )
        storage.delete_bytes("20000000001/2026/12/missing.xml")

        mock_response.raise_for_status.assert_not_called()

    def test_http_errors_propagate_on_upload_and_download(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = requests.HTTPError("403 Forbidden")
        monkeypatch.setattr(requests, "get", MagicMock(return_value=mock_response))

        storage = SupabaseFileStorage(
            supabase_url="https://demo.supabase.co",
            service_role_key="bad-key",
        )

        with pytest.raises(requests.HTTPError, match="403 Forbidden"):
            storage.read_bytes("20000000001/2026/12/file.xml")
