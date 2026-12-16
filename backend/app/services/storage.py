import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable


class AttachmentBlobNotFoundError(FileNotFoundError):
    """Raised when an attachment's binary payload is missing from storage."""


@runtime_checkable
class AttachmentStorage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def open_stream(self, key: str) -> BinaryIO: ...

    def delete(self, key: str) -> None: ...

    def delete_prefix(self, prefix: str) -> None: ...


class LocalFilesystemStorage:
    """Local filesystem implementation of AttachmentStorage with traversal guards."""

    def __init__(self, root_dir: Path) -> None:
        self._root: Path = root_dir.resolve()

    @property
    def root_dir(self) -> Path:
        return self._root

    def _resolve_relative_path(self, relative_key: str) -> Path:
        if (
            not relative_key
            or relative_key.startswith("/")
            or "\\" in relative_key
            or "\x00" in relative_key
        ):
            raise ValueError(f"Invalid storage key: {relative_key!r}")

        parts: list[str] = relative_key.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise ValueError(f"Invalid storage key: {relative_key!r}")

        target: Path = (self._root / Path(*parts)).resolve()
        if not target.is_relative_to(self._root) or target == self._root:
            raise ValueError(f"Storage key escapes root directory: {relative_key!r}")
        return target

    def put(self, key: str, data: bytes) -> None:
        target: Path = self._resolve_relative_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)

        fd: int
        temp_path_str: str
        fd, temp_path_str = tempfile.mkstemp(
            dir=target.parent,
            prefix=".upload-",
            suffix=".tmp",
        )
        temp_path: Path = Path(temp_path_str)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
            os.replace(temp_path, target)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    def open_stream(self, key: str) -> BinaryIO:
        target: Path = self._resolve_relative_path(key)
        try:
            return target.open("rb")
        except FileNotFoundError as exc:
            raise AttachmentBlobNotFoundError(
                f"Attachment blob not found for key {key!r}.",
            ) from exc

    def delete(self, key: str) -> None:
        target: Path = self._resolve_relative_path(key)
        target.unlink(missing_ok=True)

        parent: Path = target.parent
        if parent != self._root and parent.is_relative_to(self._root):
            try:
                parent.rmdir()
            except OSError:
                pass

    def delete_prefix(self, prefix: str) -> None:
        target: Path = self._resolve_relative_path(prefix)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink(missing_ok=True)
