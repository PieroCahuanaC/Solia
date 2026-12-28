"""Structured JSON logging with explicit secret redaction for Solia."""

import json
import logging
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

_SENSITIVE_KEY_FRAGMENTS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "authorization",
    "pfx",
    "master_key",
    "database_url",
    "api_key",
    "cookie",
    "credential",
)

_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_DB_CRED_PATTERN = re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:\s/]+:)([^@\s]+)(@)")
_PUBLIC_TOKEN_PATH_PATTERN = re.compile(r"(/api/v1/public/receipts/)([^/]+)(/pdf)")


def redact_text(text: str) -> str:
    """Scrub Bearer tokens and database credentials from free-form text."""
    scrubbed = _BEARER_PATTERN.sub("Bearer [REDACTED]", text)
    scrubbed = _DB_CRED_PATTERN.sub(r"\1[REDACTED]\3", scrubbed)
    return scrubbed


def scrub_url_path(path: str) -> str:
    """Redact signed share tokens embedded inside public PDF URL paths."""
    return _PUBLIC_TOKEN_PATH_PATTERN.sub(r"\1[REDACTED]\3", path)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in _SENSITIVE_KEY_FRAGMENTS)


def redact_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of ``data`` with all sensitive keys and secret patterns redacted."""
    clean: dict[str, Any] = {}
    for key, value in data.items():
        if _is_sensitive_key(key):
            clean[key] = "[REDACTED]"
        elif isinstance(value, Mapping):
            clean[key] = redact_mapping(value)
        elif isinstance(value, str):
            clean[key] = redact_text(value)
        elif isinstance(value, bytes | bytearray):
            clean[key] = f"[REDACTED_BYTES:{len(value)}]"
        else:
            clean[key] = value
    return clean


class JsonLogFormatter(logging.Formatter):
    """Emit structured, secret-redacted JSON log records."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, Mapping):
            payload.update(redact_mapping(extra_fields))
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure the root ``solia`` logger with structured JSON formatting idempotently."""
    logger = logging.getLogger("solia")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_http_request(
    *,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
) -> None:
    """Emit a safe structured log line for an HTTP request."""
    logger = logging.getLogger("solia.http")
    logger.info(
        "http_request",
        extra={
            "structured_fields": {
                "request_id": request_id,
                "method": method,
                "path": scrub_url_path(path),
                "status_code": status_code,
                "duration_ms": round(duration_ms, 2),
            }
        },
    )


def log_sunat_event(
    *,
    operation: str,
    sunat_env: str,
    ruc: str,
    document: str,
    outcome: str,
    sunat_code: str | None,
    duration_ms: float,
) -> None:
    """Emit a safe structured log line for a SUNAT SOAP call (zero secrets)."""
    logger = logging.getLogger("solia.sunat")
    logger.info(
        "sunat_soap_call",
        extra={
            "structured_fields": {
                "operation": operation,
                "sunat_env": sunat_env,
                "ruc": ruc,
                "document": document,
                "outcome": outcome,
                "sunat_code": sunat_code,
                "duration_ms": round(duration_ms, 2),
            }
        },
    )
