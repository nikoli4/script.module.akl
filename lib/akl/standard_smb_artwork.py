"""Private SMB staging for standard scraper artwork.

This shared module has no dependency on the core AKL plugin.
It never publishes final artwork or removes recovery backups.
"""

import hashlib
import logging
import os
import re
import tempfile
import uuid

from pathlib import Path
from urllib.parse import urlsplit, unquote

from akl.standard_media import (
    normalize_standard_extension,
    standard_asset_extension_supported,
    validate_standard_media_url,
    validate_standard_asset_file,
)


# Private client-side cleanup evidence.
# Never included in the scraper submission payload.
_pending_artwork_digests = {}


class VFSArtworkError(RuntimeError):
    pass


def parse_smb_path(value):
    """Prototype parser for SMB artwork filesystem paths."""

    if not isinstance(value, str) or not value:
        raise ValueError("Missing SMB path.")

    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Invalid path character.")

    if "\\" in value:
        raise ValueError("Unexpected SMB path separator.")

    parsed = urlsplit(value)

    if parsed.scheme.lower() != "smb":
        raise ValueError("Unsupported filesystem scheme.")

    if not parsed.hostname:
        raise ValueError("Missing SMB server.")

    if parsed.query or parsed.fragment:
        raise ValueError("Unexpected URL query or fragment.")

    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Embedded credentials require separate handling.")

    if parsed.port is not None:
        raise ValueError("Explicit SMB port requires separate handling.")

    raw_parts = parsed.path.split("/")

    if raw_parts and raw_parts[0] == "":
        raw_parts.pop(0)

    if raw_parts and raw_parts[-1] == "":
        raw_parts.pop()

    if not raw_parts:
        raise ValueError("Missing SMB share.")

    parts = []

    for raw in raw_parts:

        if re.search(r"%(?![0-9a-fA-F]{2})", raw):
            raise ValueError("Invalid URL encoding.")

        part = unquote(raw, errors="strict")

        if (
            not part
            or part in (".", "..")
            or "/" in part
            or "\\" in part
            or any(ord(c) < 32 or ord(c) == 127 for c in part)
        ):
            raise ValueError("Unsafe SMB path component.")

        parts.append(part)

    return parsed.hostname.lower(), tuple(parts)

def smb_identity(value):
    host, parts = parse_smb_path(value)

    # Conservative comparison for case-insensitive SMB shares.
    return (
        host.casefold(),
        tuple(part.casefold() for part in parts),
    )


class ClientSMBArtworkBackend:

    def __init__(self, vfs=None):

        if vfs is None:
            import xbmcvfs
            vfs = xbmcvfs

        self.vfs = vfs

    def _location(self, path):

        try:
            host, parts = parse_smb_path(path)
        except ValueError as exc:
            raise VFSArtworkError(
                "Invalid SMB artwork path."
            ) from exc

        if len(parts) < 2 or path.endswith("/"):
            raise VFSArtworkError(
                "Expected an SMB file path."
            )

        parent = path.rsplit("/", 1)[0] + "/"

        return parent, parts[-1]

    def _inventory(self, parent):

        if not self.vfs.exists(parent):
            raise VFSArtworkError(
                "SMB artwork directory unavailable."
            )

        directories, files = self.vfs.listdir(parent)

        if not self.vfs.exists(parent):
            raise VFSArtworkError(
                "SMB artwork directory became unavailable."
            )

        return directories, files

    def exists(self, path):

        parent, filename = self._location(path)

        directories, files = self._inventory(parent)

        expected = filename.casefold()

        directory_matches = [
            name for name in directories
            if name.casefold() == expected
        ]

        file_matches = [
            name for name in files
            if name.casefold() == expected
        ]

        if directory_matches:
            raise VFSArtworkError(
                "Artwork path identifies a directory."
            )

        if len(file_matches) > 1:
            raise VFSArtworkError(
                "Ambiguous SMB artwork filename."
            )

        listed = bool(file_matches)
        exists = self.vfs.exists(path)

        if listed != exists:
            raise VFSArtworkError(
                "SMB existence and directory listing disagree."
            )

        if not listed:

            # Confirm an apparently absent file with a second
            # directory observation before accepting absence.

            directories, files = self._inventory(parent)

            if any(
                name.casefold() == expected
                for name in directories + files
            ):
                raise VFSArtworkError(
                    "SMB artwork inventory changed."
                )

            if self.vfs.exists(path):
                raise VFSArtworkError(
                    "SMB artwork existence changed."
                )

        return listed

    def read(self, path):

        if not self.exists(path):
            raise VFSArtworkError(
                "SMB artwork file missing."
            )

        handle = self.vfs.File(path)

        try:

            expected_size = handle.size()

            if expected_size < 0:
                raise VFSArtworkError(
                    "Invalid SMB artwork size."
                )

            payload = bytes(handle.readBytes())

            if len(payload) != expected_size:
                raise VFSArtworkError(
                    "Incomplete SMB artwork read."
                )

            if handle.size() != expected_size:
                raise VFSArtworkError(
                    "SMB artwork size changed during read."
                )

        finally:
            handle.close()

        if not self.exists(path):
            raise VFSArtworkError(
                "SMB artwork disappeared during read."
            )

        return payload

    def delete(self, path):

        if not self.exists(path):
            raise VFSArtworkError(
                "SMB deletion target missing."
            )

        return self.vfs.delete(path) is True



def _validate_pending_paths(temporary, final):
    temporary_host, temporary_parts = smb_identity(temporary)
    final_host, final_parts = smb_identity(final)

    if (
        len(temporary_parts) < 2
        or len(final_parts) < 2
        or temporary.endswith("/")
        or final.endswith("/")
        or temporary_host != final_host
        or temporary_parts[:-1] != final_parts[:-1]
        or temporary_parts == final_parts
    ):
        raise ValueError("Invalid SMB staging directory.")

    filename = temporary_parts[-1]

    if not re.fullmatch(
        r"akl-artwork-[0-9a-f]{32}[.]tmp",
        filename
    ):
        raise ValueError("Invalid SMB pending artwork filename.")

    if final_parts[-1].startswith("akl-artwork-"):
        raise ValueError("Reserved SMB artwork destination.")


def discard_smb_pending_artwork(
        item, backend=None, expected_digest=None):
    temporary = item["temporary_path"]
    final = item["final_path"]

    _validate_pending_paths(temporary, final)

    if backend is None:
        backend = ClientSMBArtworkBackend()

    identity = smb_identity(temporary)

    if not backend.exists(temporary):
        _pending_artwork_digests.pop(identity, None)
        return False

    if expected_digest is None:
        expected_digest = _pending_artwork_digests.get(identity)

    if expected_digest is None:
        raise IOError(
            "Unverified SMB pending artwork retained: " + temporary
        )

    actual_digest = hashlib.sha256(
        backend.read(temporary)
    ).hexdigest()

    if actual_digest != expected_digest:
        raise IOError(
            "Unexpected SMB pending artwork retained: " + temporary
        )

    if not backend.delete(temporary):
        raise IOError("SMB pending artwork deletion failed.")

    if backend.exists(temporary):
        raise IOError("SMB pending artwork remains after deletion.")

    _pending_artwork_digests.pop(identity, None)
    return True


def stage_smb_artwork(
        rom_id,
        asset_id,
        original_path,
        final_path,
        translated_path,
        image_url,
        download,
        is_cancelled,
        overwrite_existing=False,
        backend=None):

    from akl.standard_artwork import _require_regular_staged_file

    host, parts = parse_smb_path(translated_path)

    if len(parts) < 2 or translated_path.endswith("/"):
        raise ValueError("Expected SMB artwork file.")

    if smb_identity(final_path) != smb_identity(translated_path):
        raise ValueError("SMB logical destination mismatch.")

    extension = normalize_standard_extension(
        Path(parts[-1]).suffix
    )

    if (
        extension == "url"
        or not standard_asset_extension_supported(
            asset_id, extension
        )
    ):
        raise ValueError("Unsupported physical artwork format.")

    validate_standard_media_url(image_url)

    if backend is None:
        backend = ClientSMBArtworkBackend()

    if is_cancelled():
        return None

    if backend.exists(translated_path) and not overwrite_existing:
        return None

    parent = translated_path.rsplit("/", 1)[0] + "/"

    pending = None
    expected_digest = None
    transfer_started = False
    completed = False

    try:
        with tempfile.TemporaryDirectory(
            prefix=".akl-download-"
        ) as private_directory:

            temporary = (
                Path(private_directory) / ("asset." + extension)
            )

            if is_cancelled():
                return None

            result = download(image_url, str(temporary))

            if is_cancelled():
                return None

            if not isinstance(result, (str, os.PathLike)):
                raise IOError("Provider did not return staged artwork.")

            if Path(result) != temporary:
                raise IOError("Provider returned unexpected artwork path.")

            info = _require_regular_staged_file(temporary)

            if info.st_size <= 0:
                raise ValueError("Empty staged artwork.")

            payload = temporary.read_bytes()

            if len(payload) != info.st_size:
                raise IOError("Staged artwork size changed.")

            validate_standard_asset_file(
                payload, asset_id, extension, image_url
            )

            if is_cancelled():
                return None

            pending = parent + (
                "akl-artwork-" + uuid.uuid4().hex + ".tmp"
            )

            _validate_pending_paths(pending, translated_path)

            if backend.exists(pending):
                raise IOError("SMB pending artwork already exists.")

            if is_cancelled():
                return None

            # Transfer only to a newly generated temporary filename.
            # Never copy or write to the final artwork destination.
            expected_digest = hashlib.sha256(payload).hexdigest()
            transfer_started = True

            if backend.vfs.copy(str(temporary), pending) is not True:
                raise IOError("SMB pending artwork transfer failed.")

            if backend.read(pending) != payload:
                raise IOError("SMB pending artwork verification failed.")

            if is_cancelled():
                return None

        if is_cancelled():
            return None

        if backend.exists(translated_path) and not overwrite_existing:
            return None

        record = {
            "rom_id": rom_id,
            "asset_id": asset_id,
            "original_path": original_path,
            "final_path": final_path,
            "temporary_path": pending,
        }

        _pending_artwork_digests[
            smb_identity(pending)
        ] = expected_digest

        completed = True
        return record

    finally:
        if not completed and transfer_started:
            try:
                discard_smb_pending_artwork(
                    {
                        "temporary_path": pending,
                        "final_path": translated_path,
                    },
                    backend=backend,
                    expected_digest=expected_digest,
                )
            except Exception:
                logging.getLogger(__name__).exception(
                    "Could not safely clean up incomplete SMB artwork "
                    "staging; inspect retained file: %s",
                    pending,
                )
