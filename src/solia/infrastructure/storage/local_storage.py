"""In-memory and local-disk FileStoragePort adapters for offline tests and local dev."""

from pathlib import Path


def _normalize_key(path: str) -> str:
    normalized = path.replace("\\", "/").lstrip("/")
    if not normalized:
        raise ValueError("Storage path must be a non-empty relative path.")
    return normalized


class InMemoryFileStorage:
    """Fast dictionary-backed FileStoragePort for offline unit and repository tests."""

    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._content_types: dict[str, str] = {}

    def save_bytes(self, path: str, content: bytes, content_type: str) -> str:
        key = _normalize_key(path)
        self._objects[key] = content
        self._content_types[key] = content_type
        return key

    def read_bytes(self, path: str) -> bytes:
        key = _normalize_key(path)
        if key not in self._objects:
            raise FileNotFoundError(f"Object not found in InMemoryFileStorage: {key}")
        return self._objects[key]

    def delete_bytes(self, path: str) -> None:
        key = _normalize_key(path)
        self._objects.pop(key, None)
        self._content_types.pop(key, None)


class LocalDiskFileStorage:
    """Filesystem-backed FileStoragePort rooted at a local directory."""

    def __init__(self, root_dir: Path) -> None:
        self._root_dir = root_dir.resolve()
        self._root_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, path: str) -> tuple[str, Path]:
        key = _normalize_key(path)
        target = (self._root_dir / key).resolve()
        if not str(target).startswith(str(self._root_dir)):
            raise ValueError(f"Storage path escapes configured root directory: {path}")
        return key, target

    def save_bytes(self, path: str, content: bytes, content_type: str) -> str:
        del content_type
        key, target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return key

    def read_bytes(self, path: str) -> bytes:
        _, target = self._resolve(path)
        if not target.exists():
            raise FileNotFoundError(f"Object not found on local disk: {path}")
        return target.read_bytes()

    def delete_bytes(self, path: str) -> None:
        _, target = self._resolve(path)
        if target.exists():
            target.unlink()
